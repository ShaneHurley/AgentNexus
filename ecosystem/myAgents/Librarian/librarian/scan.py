"""Build a complete inventory and publish it in one catalog transaction."""
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
from pathlib import Path
import os
import re
import tempfile
import time
import zlib

from . import privacy
from .access import identity, metadata_changed
from .common import Error, digest, packed, require, uid, utc
from .config import MAX_INPUT, PARSER, comparison, privacy_policy
from .extract import BARE, OFFICE, TEXT, extract, python_syntax
from .store import (
    EMPTY,
    _default_project_id,
    _has_table,
    advance,
    apply_member_deltas,
    assert_reconciled,
    current,
    index_manifest_projects,
    lock,
    status,
    sync_active_chunks,
    transaction,
)

FIELDS = ("path", "doc", "rev", "device", "inode", "mtime_ns", "status", "reason", "parser", "ctime_ns")
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z0-9]|$)|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
_UNICODE_PART_RE = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
_IDENT_RE = re.compile(r"\b(?:[A-Za-z_][A-Za-z0-9_]{1,80}|[^\W\d_]{2,80})\b", re.UNICODE)
_DECL_RE = re.compile(
    r"(?m)^\s*(?:async\s+def|def|class|function|func|fn|struct|interface|type|const|let|var)\s+([A-Za-z_][A-Za-z0-9_]{1,80})"
)
_BACKTICK_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_.-]{1,80})`")
_MAX_SYMBOLS_PER_CHUNK = 100


def split_identifier(name: str) -> list[str]:
    """Split camelCase, PascalCase, snake_case, kebab-case, acronyms, and digits."""
    tokens = []
    for segment in re.findall(r"[^\W_]+", name, re.UNICODE):
        if segment.isascii():
            for part in _CAMEL_RE.findall(segment):
                tokens.append(part.casefold())
        else:
            # Handle Unicode words with embedded digits or ASCII case transitions.
            sub_tokens = []
            for piece in _UNICODE_PART_RE.findall(segment):
                if piece.isascii():
                    sub_tokens.extend(part.casefold() for part in _CAMEL_RE.findall(piece))
                else:
                    buf = []
                    for ch in piece:
                        if buf and buf[-1].islower() and ch.isupper():
                            sub_tokens.append("".join(buf).casefold())
                            buf = [ch]
                        else:
                            buf.append(ch)
                    if buf:
                        sub_tokens.append("".join(buf).casefold())
            tokens.extend(sub_tokens or [segment.casefold()])
    return tokens


def _is_compound_identifier(name: str) -> bool:
    if "_" in name or "-" in name or "." in name:
        return True
    has_lower = any(c.islower() for c in name)
    has_upper = any(c.isupper() for c in name)
    has_digit = any(c.isdigit() for c in name)
    return (has_lower and has_upper) or ((has_lower or has_upper) and has_digit)


def _chunk_line_span(loc_dict: dict) -> tuple[int, int]:
    start = int(loc_dict.get("start", 1))
    end = int(loc_dict.get("end", start))
    return start, end


def extract_symbols_for_revision(path: str, raw: bytes | None, chunk_rows: list[tuple]) -> list[tuple]:
    """Extract raw and split symbols per chunk for the Schema 9 symbols table.

    chunk_rows items: (chunk_id, rev, path, index, loc_json, heading, body)
    Returns tuples: (chunk_id, raw_symbol, normalized_symbol, split_tokens, kind, loc_json)
    """
    if not chunk_rows:
        return []
    suffix = Path(path).suffix.lower()
    ast_by_line = defaultdict(list)
    if suffix == ".py" and raw is not None and len(raw) <= 1024**2:
        for lineno, name, kind in python_syntax(raw, ".pyast")[0]:
            ast_by_line[lineno].append((name, kind))

    results = []
    for chunk_id, _rev, _path, _index, loc_json, heading, body in chunk_rows:
        loc_dict = json.loads(loc_json) if isinstance(loc_json, str) else loc_json
        start, end = _chunk_line_span(loc_dict)
        seen = {}
        for lineno in range(start, end + 1):
            for sym_name, sym_kind in ast_by_line.get(lineno, ()):
                seen.setdefault(sym_name, sym_kind)
        for match in _DECL_RE.finditer(body):
            seen.setdefault(match.group(1), "declaration")
        for match in _BACKTICK_RE.finditer(body):
            seen.setdefault(match.group(1), "identifier")
        if heading:
            for ident in _IDENT_RE.findall(heading):
                if len(ident) >= 2 and (_is_compound_identifier(ident) or not ident.isascii()):
                    seen.setdefault(ident, "heading_symbol")
        for ident in _IDENT_RE.findall(body):
            if _is_compound_identifier(ident) or (not ident.isascii() and len(ident) >= 2):
                seen.setdefault(ident, "identifier")
            if len(seen) >= _MAX_SYMBOLS_PER_CHUNK:
                break

        for raw_sym, kind in list(seen.items())[:_MAX_SYMBOLS_PER_CHUNK]:
            parts = split_identifier(raw_sym)
            if not parts:
                continue
            collapsed = "".join(parts)
            split_tokens = " ".join(dict.fromkeys([*parts, collapsed, raw_sym.casefold()]))
            results.append((chunk_id, raw_sym, collapsed, split_tokens, kind, loc_json))
    return results


def _managed_exclusions(db, ws, source):
    """Exclude managed published docs and active staging dirs by identity/manifest, keeping human docs."""
    exclude_paths = []
    exclude_prefixes = []
    exclude_identities = set()
    try:
        ws_st = ws.directory.lstat()
        exclude_identities.add(identity(ws_st))
    except OSError:
        pass
    ws_root = ws.path.resolve()

    def rel_in_ws(candidate):
        if not candidate:
            return None
        p = Path(candidate)
        if not p.is_absolute():
            return candidate.strip("/")
        try:
            return p.resolve().relative_to(ws_root).as_posix()
        except ValueError:
            return None

    if _has_table(db, "docs_manifests"):
        for row in db.execute(
            "SELECT docs_root, files_json FROM docs_manifests WHERE active=1 AND mode='published'"
        ):
            docs_rel = rel_in_ws(row["docs_root"])
            if docs_rel is None:
                continue
            try:
                files_data = json.loads(row["files_json"])
            except (TypeError, ValueError):
                continue
            items = files_data.keys() if isinstance(files_data, dict) else (
                files_data if isinstance(files_data, list) else ()
            )
            for item in items:
                if not isinstance(item, str) or not item:
                    continue
                item_rel = item.lstrip("/")
                full_rel = f"{docs_rel}/{item_rel}" if docs_rel and not item_rel.startswith(docs_rel + "/") else item_rel
                exclude_paths.append(full_rel)

    if _has_table(db, "md_publications"):
        for row in db.execute(
            "SELECT temp_location FROM md_publications WHERE state NOT IN ('committed', 'rolled_back') AND temp_location IS NOT NULL"
        ):
            loc = row["temp_location"]
            rel = rel_in_ws(loc)
            if rel:
                exclude_prefixes.append(rel)
            try:
                st = Path(loc).lstat()
                exclude_identities.add(identity(st))
            except OSError:
                pass

    source.set_managed_exclusions(
        exclude_prefixes=exclude_prefixes,
        exclude_paths=exclude_paths,
        exclude_identities=exclude_identities,
    )


def record_dirty(db, paths, reason="modified", generation=None):
    """Coalesce dirty relative paths into dirty_paths table inside caller's write transaction."""
    if not _has_table(db, "dirty_paths"):
        return 0
    gen = current(db) if generation is None else generation
    now = utc()
    rows = [(p, reason, now, gen) for p in sorted(set(paths)) if p]
    if not rows:
        return 0
    db.executemany(
        """INSERT INTO dirty_paths(path, reason, observed_at, generation, state)
           VALUES(?,?,?,?,'pending')
           ON CONFLICT(path) DO UPDATE SET
             reason=excluded.reason,
             observed_at=excluded.observed_at,
             generation=excluded.generation,
             state='pending'""",
        rows,
    )
    return len(rows)


def clear_dirty(db, paths=None):
    """Remove resolved dirty_paths entries inside caller's write transaction."""
    if not _has_table(db, "dirty_paths"):
        return
    if paths is None:
        db.execute("DELETE FROM dirty_paths WHERE state='pending'")
    else:
        db.executemany("DELETE FROM dirty_paths WHERE path=?", [(p,) for p in paths])


def _active_catalog_snapshot(db, generation):
    """Return active member metadata keyed by path (preferring member_intervals on Schema 9+)."""
    if _has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)
    ).fetchone():
        return {
            row["path"]: dict(row)
            for row in db.execute(
                """SELECT path, doc, rev, device, inode, mtime_ns, ctime_ns, size, sha256, status, reason, parser, project_id
                   FROM member_intervals
                   WHERE from_g<=? AND (to_g IS NULL OR to_g>?)""",
                (generation, generation),
            )
        }
    return {
        row["path"]: dict(row)
        for row in db.execute(
            """SELECT m.path, m.doc, m.rev, m.device, m.inode, m.mtime_ns, m.ctime_ns,
                      r.size, r.sha256, m.status, m.reason, m.parser
               FROM visible_members m LEFT JOIN revisions r USING(rev) WHERE m.g=?""",
            (generation,),
        )
    }


def check_staleness(db, ws, *, max_entries=20000, seconds=1.0, persist_dirty=False) -> dict:
    """Inexpensive metadata and dirty-journal check before trusting cached maps or packets (A05, P02)."""
    gen = current(db)
    interrupted_ops = []
    if _has_table(db, "refresh_journal"):
        interrupted_ops = [
            row["op_id"]
            for row in db.execute(
                "SELECT op_id FROM refresh_journal WHERE state IN ('started', 'staging', 'interrupted') ORDER BY started_at"
            )
        ]
    recorded_dirty = {}
    if _has_table(db, "dirty_paths"):
        recorded_dirty = {
            row["path"]: row["reason"]
            for row in db.execute("SELECT path, reason FROM dirty_paths WHERE state='pending' ORDER BY path")
        }
    ws_dirty = bool(db.execute("SELECT dirty FROM workspace WHERE singleton=1").fetchone()["dirty"])
    members = _active_catalog_snapshot(db, gen)
    if len(members) > max_entries:
        return {
            "generation": gen,
            "freshness": "unknown",
            "stale": True,
            "incomplete": True,
            "pending_count": len(recorded_dirty),
            "pending_paths": sorted(recorded_dirty)[:25],
            "interrupted_ops": interrupted_ops,
            "unreadable_subtrees": [],
            "reason": "entry_budget_exceeded",
        }

    dep_sizes = {
        row[0]: row[1]
        for row in db.execute("SELECT path, size FROM visible_dependencies WHERE g=?", (gen,))
    }
    for path, entry in members.items():
        if entry["size"] is None and path in dep_sizes:
            entry["size"] = dep_sizes[path]

    pending_changes = dict(recorded_dirty)
    unreadable_subtrees = []
    incomplete = False
    incomplete_reason = None
    seen = set()
    deadline = time.monotonic() + seconds

    try:
        with ws.source() as source:
            _managed_exclusions(db, ws, source)
            for count, (path, st, override) in enumerate(source.walk()):
                if count >= max_entries:
                    incomplete, incomplete_reason = True, "entry_budget_exceeded"
                    break
                if time.monotonic() > deadline:
                    incomplete, incomplete_reason = True, "time_budget_exceeded"
                    break
                if override == "unreadable-subtree":
                    unreadable_subtrees.append(path)
                    incomplete, incomplete_reason = True, "unreadable_subtree"
                    continue
                if override == "unsafe-name":
                    path = "[unsafe-name-" + digest(os.fsencode(path))[:16] + "]"
                seen.add(path)
                held = members.get(path)
                if override:
                    if held and held["status"] == "indexed":
                        pending_changes.setdefault(path, "excluded")
                    continue
                if not held:
                    pending_changes.setdefault(path, "added")
                elif held["status"] in ("failed", "unstable"):
                    pending_changes.setdefault(path, held["reason"] or held["status"])
                elif metadata_changed(held, st):
                    pending_changes.setdefault(path, "modified")
    except (Error, OSError):
        incomplete, incomplete_reason = True, "unreadable_source"

    if not incomplete:
        for path, held in members.items():
            if path not in seen and held["status"] in ("indexed", "unsupported"):
                pending_changes.setdefault(path, "deleted")

    if persist_dirty and pending_changes:
        for path, reason in pending_changes.items():
            if path not in recorded_dirty:
                record_dirty(db, [path], reason=reason, generation=gen)

    if incomplete or unreadable_subtrees:
        freshness, stale = "unknown", True
        reason = incomplete_reason or "unreadable_subtree"
    elif interrupted_ops:
        freshness, stale = "stale", True
        reason = "interrupted_refresh"
    elif pending_changes:
        freshness, stale = "pending", True
        reason = "pending_changes"
    elif ws_dirty or any(m["status"] in ("failed", "unstable") for m in members.values()):
        freshness, stale = "stale", True
        reason = "workspace_dirty"
    else:
        freshness, stale = "fresh", False
        reason = None

    return {
        "generation": gen,
        "freshness": freshness,
        "stale": stale,
        "incomplete": incomplete,
        "pending_count": len(pending_changes),
        "pending_paths": sorted(pending_changes)[:25],
        "interrupted_ops": interrupted_ops,
        "unreadable_subtrees": unreadable_subtrees,
        "reason": reason,
    }


def keep_blob(ws, sha, raw, used):
    path = ws.directory / "blobs" / sha
    if path.exists():
        return (sha if not path.is_symlink() and digest(path.read_bytes()) == sha else None), used
    if used + len(raw) > ws.policy["retain_mib"] * 1024**2:
        return None, used
    fd, stage = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(stage, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        os.unlink(stage)
    return sha, used + len(raw)


def member(path, old, observation, state, reason=None, parser=None):
    return (path, old["doc"] if old else None, old["rev"] if old else None,
            observation.st_dev if observation else None, observation.st_ino if observation else None,
            observation.st_mtime_ns if observation else None, state, reason, parser,
            observation.st_ctime_ns if observation else None)


def _validate_move_map(move_map):
    """Ensure approved move lineage applies strictly to unambiguous 1->1 moves."""
    if not move_map:
        return {}
    sources = list(move_map.values())
    destinations = list(move_map.keys())
    require(len(sources) == len(set(sources)) and len(destinations) == len(set(destinations)),
            "CONFLICT", "Ambiguous move mapping cannot transfer lineage")
    return {dst: src for dst, src in move_map.items() if src != dst}


def build_catalog(ws, db, source, base, heartbeat=None, move_map=None, full=False):
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="trusted-office") as pool:
        return _inventory(ws, db, source, base, pool, heartbeat, move_map, full)


def _inventory(ws, db, source, base, pool, heartbeat, move_map, full):
    priv = privacy_policy(ws.policy)
    previous = {r["path"]: r for r in db.execute(
        """SELECT m.*, r.sha256, r.ordinal, r.blob, r.size FROM visible_members m
           LEFT JOIN revisions r USING(rev) WHERE g=?""", (base,))}
    previous_deps = {
        r["path"]: (r["path"], r["sha256"], r["size"], r["status"])
        for r in db.execute("SELECT path, sha256, size, status FROM visible_dependencies WHERE g=?", (base,))
    }
    validated_moves = _validate_move_map(move_map)
    moved_sources = {}
    for src in validated_moves.values():
        if src in previous:
            moved_sources[src] = previous.pop(src)
    for dst, src in validated_moves.items():
        if src in moved_sources:
            previous[dst] = moved_sources[src]

    candidates = {}
    interval_entries = {}
    dependencies = {}
    revisions, chunks, raw_by_rev, unreadable = [], {}, {}, []
    collisions = Counter()
    extractions = 0
    used = sum(f.stat().st_size for f in (ws.directory / "blobs").iterdir()
               if f.is_file() and not f.is_symlink()) if ws.policy["retain_mib"] else 0
    pending = deque()
    pending_bytes = 0

    def _set_candidate(path, row_tuple, size=None, sha256=None):
        candidates[path] = row_tuple
        _, doc, rev, dev, ino, mtime_ns, st_name, reason, parser, ctime_ns = row_tuple
        interval_entries[path] = {
            "path": path,
            "doc": doc,
            "rev": rev,
            "device": dev,
            "inode": ino,
            "mtime_ns": mtime_ns,
            "ctime_ns": ctime_ns,
            "size": size,
            "sha256": sha256,
            "status": st_name,
            "reason": reason,
            "parser": parser,
        }

    def record(path, prior, st, sha, raw, advance_revision, parsed):
        nonlocal used, extractions
        doc = prior["doc"] if prior and prior["doc"] else uid()
        rev = uid() if advance_revision else prior["rev"]
        extracted, reason = parsed
        extractions += 1
        state = "failed" if reason else "indexed"
        if advance_revision:
            blob = None
            if ws.policy["retain_mib"] and state == "indexed":
                blob, used = keep_blob(ws, sha, raw, used)
                if not blob:
                    reason = "snapshot-quota-or-integrity"
            revisions.append((rev, doc, (prior["ordinal"] or 0) + 1 if prior else 1,
                              sha, len(raw), utc(), blob))
            if path.lower().endswith(".py"):  # only Python needs its bytes again, for symbols
                raw_by_rev[rev] = zlib.compress(raw, 1)
        row_tuple = (path, doc, rev, st.st_dev, st.st_ino, st.st_mtime_ns, state, reason, PARSER,
                     st.st_ctime_ns)
        _set_candidate(path, row_tuple, size=len(raw), sha256=sha)
        if state == "failed":
            dependencies[path] = (path, sha, st.st_size, "hashed")
        if extracted:
            # Held compressed until publication: a first scan otherwise keeps every passage as objects.
            chunks[rev] = zlib.compress(packed(
                [(rev, path, index, packed(loc), heading, quote)
                 for index, (loc, quote, heading) in enumerate(extracted)]).encode(), 1)

    def hash_dependency(path, st):
        prior, known = previous.get(path), previous_deps.get(path)
        # Reuse the recorded hash while the file's identity, size and modification time all match.
        if (not full and prior and known and known[3] == "hashed" and known[2] == st.st_size
                and (prior["device"], prior["inode"], prior["mtime_ns"]) ==
                (st.st_dev, st.st_ino, st.st_mtime_ns)
                and prior["ctime_ns"] in (None, st.st_ctime_ns)):
            dependencies[path] = (path, *known[1:])
            return
        try:
            read_st, sha, _ = source.read(path, capture=False, limit=MAX_INPUT)
        except Error as error:
            if error.code == "UNAVAILABLE":
                dependencies[path] = (path, None, st.st_size, "oversized")
        except OSError:
            pass
        else:
            dependencies[path] = (path, sha, read_st.st_size, "hashed")

    def drain():
        nonlocal pending_bytes
        args, file_size, future = pending.popleft()
        if heartbeat:
            heartbeat()
        record(*args, future.result())
        pending_bytes -= file_size

    for path, st, override in source.walk():
        if heartbeat:
            heartbeat()
        if override == "unsafe-name":
            path = "[unsafe-name-" + digest(os.fsencode(path))[:16] + "]"
        collisions[comparison(path)] += 1
        prior = previous.get(path)
        if override == "unreadable-subtree":
            unreadable.append(path)
            _set_candidate(path, member(path, prior, st, "failed", override),
                           size=prior["size"] if prior else None,
                           sha256=prior["sha256"] if prior else None)
            continue
        if override:
            _set_candidate(path, member(path, None, st, "excluded", override))
            continue
        file = Path(path)
        suffix = file.suffix.lower()
        if suffix not in TEXT | OFFICE and file.name.lower() not in BARE:
            hash_dependency(path, st)
            dep = dependencies.get(path)
            _set_candidate(path, member(path, None, st, "unsupported", "unsupported-format"),
                           size=dep[2] if dep else st.st_size, sha256=dep[1] if dep else None)
            continue
        if suffix in OFFICE and not ws.policy["trusted_office"]:
            hash_dependency(path, st)
            dep = dependencies.get(path)
            _set_candidate(path, member(path, None, st, "unsupported", "trusted-office-disabled"),
                           size=dep[2] if dep else st.st_size, sha256=dep[1] if dep else None)
            continue
        try:
            read_limit = priv["office_max_bytes"] if suffix in OFFICE else MAX_INPUT
            st, sha, raw = source.read(path, capture=True, limit=read_limit)
        except (Error, OSError) as error:
            state, reason = "failed", "read-failure"
            if isinstance(error, Error):
                if error.code == "UNAVAILABLE":
                    dependencies[path] = (path, None, st.st_size, "oversized")
                state, reason = {
                    "STALE": ("unstable", "source-changing"),
                    "UNAVAILABLE": ("failed", "size-limit"),
                    "DENIED": ("excluded", "changed-to-excluded"),
                }.get(error.code, (state, reason))
            elif isinstance(error, FileNotFoundError):
                state, reason = "unstable", "source-disappeared"
            _set_candidate(path, member(path, prior, st, state, reason),
                           size=prior["size"] if prior else None,
                           sha256=prior["sha256"] if prior else None)
            continue
        same_bytes = prior and prior["sha256"] == sha
        reusable_derivation = prior and (prior["status"] == "indexed" or prior["reason"] in
                                          {"invalid-utf8", "binary-text", "malformed-document",
                                           "archive-limit", "encrypted", "no-extractable-text",
                                           "output-limit", "input-limit"})
        if same_bytes and reusable_derivation and prior["parser"] == PARSER:
            old = tuple(prior[k] for k in FIELDS)
            # A timestamp-only touch does not change the published evidence.
            if old[3:5] == (st.st_dev, st.st_ino):
                _set_candidate(path, (path, *old[1:]), size=len(raw), sha256=sha)
            else:
                _set_candidate(path, member(path, prior, st, prior["status"], prior["reason"], PARSER),
                               size=len(raw), sha256=sha)
            if prior["status"] == "failed":
                dependencies[path] = (path, sha, st.st_size, "hashed")
            continue
        arguments = (path, prior, st, sha, raw, not same_bytes)
        if suffix in OFFICE:
            while pending and (len(pending) >= 16 or pending_bytes + len(raw) > 128 * 1024**2):
                drain()
            pending.append((arguments, len(raw), pool.submit(
                extract,
                raw,
                suffix,
                ws.directory / "staging",
                trusted_office=bool(ws.policy["trusted_office"]),
                policy=ws.policy,
                rel_path=path,
                timeout=priv["office_timeout_s"],
            )))
            pending_bytes += len(raw)
        else:
            record(*arguments, extract(
                raw,
                suffix,
                ws.directory / "staging",
                trusted_office=bool(ws.policy["trusted_office"]),
                policy=ws.policy,
                rel_path=path,
                timeout=priv["office_timeout_s"],
            ))
    while pending:
        drain()
    for path, prior in previous.items():
        if path not in candidates and any(not p or path.startswith(p + "/") for p in unreadable):
            _set_candidate(path, member(path, prior, None, "failed", "unavailable-subtree"),
                           size=prior["size"], sha256=prior["sha256"])
    for path, item in list(candidates.items()):
        if item[6] == "indexed" and collisions[comparison(path)] > 1:
            updated = (*item[:7], "ambiguous-name", *item[8:])
            candidates[path] = updated
            interval_entries[path]["reason"] = "ambiguous-name"
    return (previous, previous_deps, candidates, interval_entries, dependencies,
            revisions, chunks, raw_by_rev, extractions, unreadable)


def _classify_renames_and_reuses(db, generation, previous, candidates, revisions, retired):
    """Classify 1->1 vs ambiguous rename candidates and detect path reuse without silent approval transfer."""
    disappeared_by_key = defaultdict(list)
    for old in previous.values():
        if old["doc"] in retired and old["sha256"]:
            proj = _default_project_id(db, old["path"], generation)
            disappeared_by_key[(proj, old["sha256"])].append(old)

    appeared_by_key = defaultdict(list)
    rev_to_candidate = {item[2]: item for item in candidates.values() if item[2]}
    for revision in revisions:
        rev_id, doc_id, ordinal, sha, _size, _obs, _blob = revision
        if ordinal == 1:
            cand = rev_to_candidate.get(rev_id)
            if cand:
                proj = _default_project_id(db, cand[0], generation)
                appeared_by_key[(proj, sha)].append((rev_id, doc_id, cand))

    rename_candidates = []
    for key, new_list in appeared_by_key.items():
        old_list = disappeared_by_key.get(key, [])
        if not old_list:
            continue
        unambiguous = len(old_list) == 1 and len(new_list) == 1
        basis = "same-bytes-after-path-disappeared" if unambiguous else "ambiguous-copy-or-rename-candidate"
        for rev_id, doc_id, cand in new_list:
            for old in old_list[:10]:
                db.execute(
                    """INSERT INTO edges(id,subject,target,relation,basis,reviewed,valid_from)
                       VALUES(?,?,?,'related_to',?,0,?)""",
                    (uid(), rev_id, old["rev"], basis, generation),
                )
        if unambiguous:
            old = old_list[0]
            rev_id, doc_id, cand = new_list[0]
            same_inode = (old["device"], old["inode"]) == (cand[3], cand[4]) and old["inode"] is not None
            rename_candidates.append({
                "status": "unambiguous_candidate",
                "project_id": key[0],
                "old_path": old["path"],
                "new_path": cand[0],
                "old_doc": old["doc"],
                "new_doc": doc_id,
                "same_inode": same_inode,
                "approval_transferred": False,
            })
        else:
            rename_candidates.append({
                "status": "ambiguous_unresolved",
                "project_id": key[0],
                "old_paths": sorted(o["path"] for o in old_list),
                "new_paths": sorted(c[0][0] if isinstance(c[0], tuple) else c[2][0] for c in new_list),
                "approval_transferred": False,
            })

    path_reuses = []
    for revision in revisions:
        rev_id, doc_id, ordinal, _sha, _size, _obs, _blob = revision
        if ordinal != 1:
            continue
        cand = rev_to_candidate.get(rev_id)
        if not cand:
            continue
        path = cand[0]
        if _has_table(db, "member_intervals"):
            prior_docs = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT doc FROM member_intervals WHERE path=? AND doc IS NOT NULL AND doc!=? AND from_g<?",
                    (path, doc_id, generation),
                )
            ]
        else:
            prior_docs = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT doc FROM members WHERE path=? AND doc IS NOT NULL AND doc!=? AND g<?",
                    (path, doc_id, generation),
                )
            ]
        if prior_docs:
            path_reuses.append({
                "path": path,
                "previous_docs": sorted(prior_docs),
                "new_doc": doc_id,
                "approval_transferred": False,
            })
    return rename_candidates, path_reuses


def scan(ws, full=False, before_publish=None, writer=True, lease_check=None, finish_job=None, heartbeat=None, move_map=None,
         allow_pending=False, journal_op_id=None, recovered_ops=(), lock_timeout=None):
    # Every scan hashes its text sources, which covers same-metadata edits without a watcher.
    # Unsupported files are rehashed only when their metadata changes, or on a full scan.
    writer_ctx = (
        lock(ws.directory / "writer.lock", timeout=lock_timeout)
        if writer and lock_timeout is not None
        else (ws.writer() if writer else nullcontext())
    )
    with writer_ctx, ws.database() as db, ws.source() as source:
        if not allow_pending:
            assert_reconciled(db)
        _managed_exclusions(db, ws, source)
        base = current(db)
        (previous, previous_deps, candidates, interval_entries, dependencies,
         revisions, chunks, raw_by_rev, extractions, unreadable) = build_catalog(
            ws, db, source, base, heartbeat, move_map, full
        )
        counts = dict(EMPTY)
        for item in candidates.values():
            counts[item[6]] += 1
        changed = bool(revisions) or len(previous) != len(candidates) or any(
            tuple(previous[path][key] for key in FIELDS) != item if path in previous else True
            for path, item in candidates.items()
        ) or previous_deps != dependencies
        with ws.source():
            pass
        rename_candidates, path_reuses = [], []
        delta = {"inserted": 0, "closed": 0, "unchanged": len(candidates)}
        with transaction(db, write=True):
            require(current(db) == base, "STALE", "Catalog changed before scan publication")
            if lease_check:
                lease_check(db)
            if changed:
                generation = advance(db, ws, "scan", counts)
                for revision in revisions:
                    db.execute("INSERT OR IGNORE INTO documents(doc,created_g) VALUES(?,?)",
                               (revision[1], generation))
                    db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)", revision)
                if _has_table(db, "interval_manifests"):
                    db.execute("INSERT INTO interval_manifests VALUES(?)", (generation,))
                else:
                    db.executemany("INSERT INTO members VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                   ((generation, *item) for item in candidates.values()))
                db.executemany("INSERT INTO dependency_files VALUES(?,?,?,?,?)",
                               ((generation, *dep) for dep in dependencies.values()))
                if _has_table(db, "member_intervals"):
                    delta = apply_member_deltas(db, generation, interval_entries)
                index_manifest_projects(db, generation)

                old_docs = {r["doc"] for r in previous.values() if r["doc"]}
                new_docs = {item[1] for item in candidates.values() if item[1]}
                retired = old_docs - new_docs
                db.executemany("UPDATE documents SET retired_g=? WHERE doc=?",
                               ((generation, doc) for doc in retired))
                rename_candidates, path_reuses = _classify_renames_and_reuses(
                    db, generation, previous, candidates, revisions, retired
                )

                # One revision at a time, releasing its bytes and passages as they are stored.
                has_symbols = _has_table(db, "symbols")
                rev_to_doc = {r[0]: r[1] for r in revisions}
                doc_by_rev = None
                for rev_id in list(chunks):
                    rev_chunks = []
                    for rev, path, index, loc, heading, quote in json.loads(zlib.decompress(chunks.pop(rev_id))):
                        cursor = db.execute("""INSERT OR IGNORE INTO chunks
                          (chunk,rev,parser,sequence,locator,heading,body,sha256) VALUES(?,?,?,?,?,?,?,?)""",
                                            (uid(), rev, PARSER, index, loc, heading, quote, digest(quote.encode())))
                        if cursor.rowcount:
                            db.execute("INSERT INTO chunks_fts(rowid,title,heading,body,path) VALUES(?,?,?,?,?)",
                                       (cursor.lastrowid, Path(path).stem, heading, quote, path))
                            chunk_id = db.execute("SELECT chunk FROM chunks WHERE rowid=?",
                                                  (cursor.lastrowid,)).fetchone()[0]
                            rev_chunks.append((chunk_id, rev, path, index, loc, heading, quote))
                    raw = raw_by_rev.pop(rev_id, None)
                    raw = None if raw is None else zlib.decompress(raw)
                    if not has_symbols or not rev_chunks:
                        continue
                    path = rev_chunks[0][2]
                    doc_id = rev_to_doc.get(rev_id)
                    if not doc_id:
                        if doc_by_rev is None:
                            doc_by_rev = {item[2]: item[1] for item in candidates.values()}
                        doc_id = doc_by_rev.get(rev_id)
                    if not doc_id:
                        continue
                    proj = _default_project_id(db, path, generation)
                    sym_rows = []
                    for chunk_id, raw_sym, norm_sym, split_tok, kind, loc_json in extract_symbols_for_revision(
                        path, raw, rev_chunks
                    ):
                        red_sym, sym_om = privacy.redact_text(raw_sym, policy=ws.policy, surface="storage")
                        if sym_om or red_sym != raw_sym:
                            continue
                        sym_rows.append((proj, doc_id, rev_id, chunk_id, path, raw_sym, norm_sym, split_tok, kind, loc_json))
                    db.executemany(
                        """INSERT INTO symbols(project_id,doc,rev,chunk,path,raw_symbol,normalized_symbol,split_tokens,kind,locator)
                           VALUES(?,?,?,?,?,?,?,?,?,?)""",
                        sym_rows,
                    )

                if _has_table(db, "active_chunks"):
                    sync_active_chunks(db, generation)

                if _has_table(db, "claim_queue") and _has_table(db, "claims"):
                    from .claim_links import refresh_claim_queue
                    refresh_claim_queue(db, g=generation, reason="scan")

            clear_dirty(db)
            if _has_table(db, "refresh_journal"):
                now = utc()
                if recovered_ops:
                    db.executemany(
                        "UPDATE refresh_journal SET state='recovered', finished_at=? WHERE op_id=?",
                        [(now, op) for op in recovered_ops],
                    )
                summary_json = packed({
                    "counts": counts,
                    "delta": delta,
                    "new_revisions": len(revisions),
                    "extractions": extractions,
                    "unreadable_subtrees": unreadable,
                })
                if journal_op_id:
                    db.execute(
                        "UPDATE refresh_journal SET target_g=?, state=?, summary=?, finished_at=? WHERE op_id=?",
                        (current(db), "committed" if changed else "noop", summary_json, now, journal_op_id),
                    )
                elif changed:
                    db.execute(
                        """INSERT INTO refresh_journal(op_id, base_g, target_g, kind, state, summary, started_at, finished_at)
                           VALUES(?,?,?,'scan','committed',?,?,?)""",
                        (uid(), base, current(db), summary_json, now, now),
                    )

            db.execute("UPDATE workspace SET last_success=?,dirty=?", (utc(), bool(counts["failed"] or counts["unstable"])))
            partial = bool(unreadable or counts["failed"] or counts["unstable"])
            result = dict(
                status(db, ws),
                new_revisions=len(revisions),
                extractions=extractions,
                delta=delta,
                rename_candidates=rename_candidates,
                path_reuses=path_reuses,
                partial=partial,
                unreadable_subtrees=unreadable,
                freshness="unknown" if partial else "reconciled",
            )
            if before_publish:
                before_publish()
            if finish_job:
                finish_job(db, result)
        return result


def refresh(ws, *, full=False, paths=None, lock_timeout=5.0, before_publish=None) -> dict:
    """Reconcile dirty paths, recover interrupted refresh journal ops, and run delta/full scan."""
    with lock(ws.directory / "writer.lock", timeout=lock_timeout):
        op_id = uid()
        interrupted = []
        with ws.database() as db, transaction(db, write=True):
            assert_reconciled(db)
            base = current(db)
            if paths:
                record_dirty(db, paths, reason="explicit", generation=base)
            if _has_table(db, "refresh_journal"):
                interrupted = [
                    row["op_id"]
                    for row in db.execute(
                        "SELECT op_id FROM refresh_journal WHERE state IN ('started', 'staging', 'interrupted') ORDER BY started_at"
                    )
                ]
                if interrupted:
                    full = True
                db.execute(
                    """INSERT INTO refresh_journal(op_id, base_g, target_g, kind, state, summary, started_at, finished_at)
                       VALUES(?,?,NULL,?,'started','{}',?,NULL)""",
                    (op_id, base, "refresh_full" if full else "refresh", utc()),
                )
        try:
            return scan(
                ws,
                full=full,
                before_publish=before_publish,
                writer=False,
                journal_op_id=op_id,
                recovered_ops=interrupted,
            )
        except BaseException as error:
            with ws.database() as db, transaction(db, write=True):
                if _has_table(db, "refresh_journal"):
                    db.execute(
                        "UPDATE refresh_journal SET state='interrupted', summary=?, finished_at=? WHERE op_id=? AND state='started'",
                        (packed({"error": type(error).__name__, "message": str(error)[:400]}), utc(), op_id),
                    )
            raise
