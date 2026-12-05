"""Bounded read-only context.find and context.open over checkout, Git, and simpleIDE records."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from agent_core.contracts import ContractDenied

from .tool_broker import MAX_OUTPUT_CHARS, SECRET_PATTERNS, ToolDenied, ToolExecutionError, file_sha, redact
from .util import sha256_text

DEFAULT_LIMIT = 5
MAX_LIMIT = 20
DEFAULT_BYTE_BUDGET = 4800
MIN_BYTE_BUDGET = 256
MAX_BYTE_BUDGET = MAX_OUTPUT_CHARS
MAX_SCAN_FILE_BYTES = 1_048_576
VALID_KINDS = ("code", "git", "record")
_SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", ".mypy_cache"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _parse_budget(args: dict[str, Any]) -> tuple[int, int]:
    """Return (limit, max_bytes) from flat or nested budget arguments."""
    budget = args.get("budget")
    limit = args.get("limit")
    max_bytes = args.get("max_bytes")
    if isinstance(budget, int):
        max_bytes = budget if max_bytes is None else max_bytes
    elif isinstance(budget, dict):
        if limit is None and budget.get("max_results") is not None:
            limit = budget["max_results"]
        if max_bytes is None and budget.get("max_bytes") is not None:
            max_bytes = budget["max_bytes"]
    resolved_limit = max(1, min(MAX_LIMIT, int(limit if limit is not None else DEFAULT_LIMIT)))
    resolved_bytes = max(MIN_BYTE_BUDGET, min(MAX_BYTE_BUDGET, int(max_bytes if max_bytes is not None else DEFAULT_BYTE_BUDGET)))
    return resolved_limit, resolved_bytes


def _git_cmd(repo: Path, argv: list[str], timeout: int = 15) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *argv],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def repo_identity(repo: Path) -> dict[str, Any]:
    """Resolve repository and worktree identity server-side."""
    root = repo.resolve()
    top_cp = _git_cmd(root, ["rev-parse", "--show-toplevel"])
    git_dir_cp = _git_cmd(root, ["rev-parse", "--git-dir"])
    common_cp = _git_cmd(root, ["rev-parse", "--git-common-dir"])
    head_cp = _git_cmd(root, ["rev-parse", "HEAD"])
    branch_cp = _git_cmd(root, ["rev-parse", "--abbrev-ref", "HEAD"])
    status_cp = _git_cmd(root, ["status", "--porcelain=v1"])

    is_git = bool(top_cp and top_cp.returncode == 0)
    toplevel = str(Path(top_cp.stdout.strip()).resolve()) if is_git and top_cp.stdout.strip() else None
    git_dir = str((root / git_dir_cp.stdout.strip()).resolve()) if git_dir_cp and git_dir_cp.returncode == 0 and git_dir_cp.stdout.strip() else ""
    common_dir = str((root / common_cp.stdout.strip()).resolve()) if common_cp and common_cp.returncode == 0 and common_cp.stdout.strip() else ""
    is_linked = bool(is_git and git_dir and common_dir and git_dir != common_dir)
    worktree_id = hashlib.sha256(f"{root}:{git_dir}".encode("utf-8")).hexdigest()[:16]

    dirty_lines = [line for line in (status_cp.stdout.splitlines() if status_cp and status_cp.returncode == 0 else []) if line.strip()]
    dirty_digest = sha256_text("\n".join(sorted(dirty_lines)))[:16] if dirty_lines else None
    return {
        "repo_root": str(root),
        "worktree_id": worktree_id,
        "git_toplevel": toplevel,
        "is_linked_worktree": is_linked,
        "head": head_cp.stdout.strip() if head_cp and head_cp.returncode == 0 else None,
        "branch": branch_cp.stdout.strip() if branch_cp and branch_cp.returncode == 0 else None,
        "dirty": bool(dirty_lines),
        "dirty_digest": dirty_digest,
    }


def _dirty_paths(repo: Path) -> set[str]:
    cp = _git_cmd(repo, ["status", "--porcelain=v1"])
    if not cp or cp.returncode != 0:
        return set()
    paths: set[str] = set()
    for line in cp.stdout.splitlines():
        if len(line) < 4:
            continue
        raw = line[3:].strip()
        if " -> " in raw:
            raw = raw.split(" -> ", 1)[1].strip()
        paths.add(raw.strip('"'))
    return paths


@lru_cache(maxsize=1)
def _load_sx_module():
    """Load simpleIDE/core/sx.py only from the trusted installed package hierarchy."""
    start = Path(__file__).resolve()
    for parent in start.parents:
        candidate = parent / "simpleIDE" / "core" / "sx.py"
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("agentnexus_simpleide_sx", candidate)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
    return None


def _tokens(query: str) -> list[str]:
    return [tok for tok in re.findall(r"[A-Za-z0-9_./-]+", query) if len(tok) >= 2] or ([query.strip()] if query.strip() else [])


def _candidate_files(broker: Any, role: str, tool: str) -> list[tuple[str, Path]]:
    """Enumerate repository files allowed by safe_path and RuntimeAuthority."""
    repo = broker.repo
    rel_paths: list[str] = []
    tracked = _git_cmd(repo, ["ls-files", "-z"])
    untracked = _git_cmd(repo, ["ls-files", "--others", "--exclude-standard", "-z"])
    if tracked and tracked.returncode == 0:
        raw = tracked.stdout.split("\0")
        if untracked and untracked.returncode == 0:
            raw.extend(untracked.stdout.split("\0"))
        seen: set[str] = set()
        for item in raw:
            if item and item not in seen:
                seen.add(item)
                rel_paths.append(item)
    else:
        for path in sorted(repo.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(repo).as_posix()
            parts = Path(rel).parts
            if any(part in _SKIP_DIRS for part in parts):
                continue
            if rel.startswith(".simpleide/") and path.suffix in {".db", ".sqlite", ".sqlite3", ".wal", ".shm"}:
                continue
            rel_paths.append(rel)

    allowed: list[tuple[str, Path]] = []
    for rel in rel_paths:
        try:
            target = broker.safe_path(rel)
            broker.authority.tool(role, tool, target=target)
        except (ToolDenied, ContractDenied):
            continue
        if target.is_file():
            allowed.append((rel, target))
    return allowed


def _search_code(broker: Any, role: str, query: str, worktree_id: str, dirty: set[str]) -> list[dict[str, Any]]:
    toks = _tokens(query)
    if not toks:
        return []
    allowed = _candidate_files(broker, role, "context.find")
    if not allowed:
        return []
    allowed_map = {rel: path for rel, path in allowed}
    hits: list[dict[str, Any]] = []
    seen_lines: set[tuple[str, int]] = set()
    rg_bin = shutil.which("rg")
    rg_succeeded = False
    if rg_bin:
        rg_file_cache: dict[str, tuple[list[str], list[str], str] | None] = {}

        def _cached_rg_file(rel: str, path: Path) -> tuple[list[str], list[str], str] | None:
            if rel in rg_file_cache:
                return rg_file_cache[rel]
            try:
                raw = path.read_bytes()
            except OSError:
                rg_file_cache[rel] = None
                return None
            raw_lines = raw.decode("utf-8", errors="replace").splitlines()
            redacted_lines = _redact_preserving_lines(raw_lines)
            digest = hashlib.sha256(raw).hexdigest()
            entry = (raw_lines, redacted_lines, digest)
            rg_file_cache[rel] = entry
            return entry

        rg_succeeded = True
        for i in range(0, len(allowed), 500):
            batch = allowed[i : i + 500]
            cmd = [rg_bin, "--with-filename", "--line-number", "--no-heading", "--color", "never", "-i", "-F", "--max-count", "3", "--max-filesize", "1M"]
            for tok in toks[:6]:
                cmd.extend(["-e", tok])
            cmd.append("--")
            cmd.extend(rel for rel, _ in batch)
            try:
                cp = subprocess.run(cmd, cwd=broker.repo, capture_output=True, text=True, timeout=10)
                if cp.returncode not in (0, 1):
                    rg_succeeded = False
                    break
                for raw_line in cp.stdout.splitlines():
                    parts = raw_line.split(":", 2)
                    if len(parts) != 3:
                        continue
                    rel, line_str, text = parts
                    if rel not in allowed_map or not line_str.isdigit():
                        continue
                    line_no = int(line_str)
                    if (rel, line_no) in seen_lines:
                        continue
                    cached = _cached_rg_file(rel, allowed_map[rel])
                    if cached is None:
                        continue
                    raw_lines, redacted_lines, digest = cached
                    if not (1 <= line_no <= len(raw_lines)) or raw_lines[line_no - 1] != text:
                        continue
                    excerpt_text = redacted_lines[line_no - 1]
                    seen_lines.add((rel, line_no))
                    hits.append(_build_code_hit(rel, line_no, text, excerpt_text, digest, toks, worktree_id, dirty, via="rg"))
            except (OSError, subprocess.TimeoutExpired):
                rg_succeeded = False
                break

    if not rg_succeeded:
        lowered = [t.lower() for t in toks]
        for rel, path in allowed:
            try:
                if path.stat().st_size > MAX_SCAN_FILE_BYTES:
                    continue
                raw = path.read_bytes()
                if b"\x00" in raw[:4096]:
                    continue
            except OSError:
                continue
            raw_lines = raw.decode("utf-8", errors="replace").splitlines()
            matched_rows: list[tuple[int, str]] = []
            for idx, line_text in enumerate(raw_lines, 1):
                low = line_text.lower()
                if any(t in low for t in lowered):
                    if (rel, idx) not in seen_lines:
                        matched_rows.append((idx, line_text))
                    if len(matched_rows) >= 3:
                        break
            if not matched_rows:
                continue
            redacted_lines = _redact_preserving_lines(raw_lines)
            digest = hashlib.sha256(raw).hexdigest()
            for idx, line_text in matched_rows:
                seen_lines.add((rel, idx))
                excerpt_text = redacted_lines[idx - 1]
                hits.append(_build_code_hit(rel, idx, line_text, excerpt_text, digest, toks, worktree_id, dirty, via="scan"))
    return hits


def _build_code_hit(
    rel: str,
    line_no: int,
    line_text: str,
    excerpt_text: str,
    sha256: str,
    toks: list[str],
    worktree_id: str,
    dirty: set[str],
    *,
    via: str,
) -> dict[str, Any]:
    lower_line = line_text.lower()
    lower_rel = rel.lower()
    matched = [t for t in toks if t.lower() in lower_line or t.lower() in lower_rel]
    is_test = "test" in lower_rel
    is_dirty = rel in dirty
    score = len(matched) * 10 + (4 if is_test else 0) + (3 if is_dirty else 0) + (5 if any(t.lower() in lower_rel for t in toks) else 0)
    reason_bits = [f"{via} matched {', '.join(matched[:3]) or 'query'} at line {line_no}"]
    if is_dirty:
        reason_bits.append("uncommitted change")
    if is_test:
        reason_bits.append("test file")
    return {
        "_score": score,
        "source_type": "code",
        "ref": f"wt:{worktree_id}:file:{rel}",
        "path": rel,
        "range": {"start": max(1, line_no - 2), "end": line_no + 2},
        "sha256": sha256,
        "reason": "; ".join(reason_bits),
        "excerpt": excerpt_text.strip()[:280],
    }


def authorized_git_revision_paths(broker: Any, role: str, tool: str, rev: str) -> list[str]:
    """Return authorized relative paths touched by a Git revision."""
    if not re.fullmatch(r"[0-9a-fA-F]{4,40}", rev):
        return []
    cp = _git_cmd(broker.repo, ["diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "-z", rev])
    if not cp or cp.returncode != 0:
        return []
    touched = [p for p in cp.stdout.split("\0") if p]
    if not touched:
        try:
            broker.authority.tool(role, tool, target=broker.repo)
            return []
        except ContractDenied:
            return []
    authorized: list[str] = []
    for rel in touched:
        try:
            target = broker.safe_path(rel)
            broker.authority.tool(role, tool, target=target)
        except (ToolDenied, ContractDenied):
            continue
        authorized.append(rel)
    return authorized


def _search_git(broker: Any, role: str, query: str, worktree_id: str, dirty: set[str]) -> list[dict[str, Any]]:
    toks = [t.lower() for t in _tokens(query)]
    if not toks:
        return []
    hits: list[dict[str, Any]] = []
    for rel in sorted(dirty):
        if any(t in rel.lower() for t in toks):
            try:
                p = broker.safe_path(rel)
                broker.authority.tool(role, "context.find", target=p)
            except (ToolDenied, ContractDenied):
                continue
            if p.is_file():
                hits.append({
                    "_score": 12,
                    "source_type": "git",
                    "ref": f"wt:{worktree_id}:file:{rel}",
                    "path": rel,
                    "range": {"start": 1, "end": 40},
                    "sha256": file_sha(p),
                    "reason": "uncommitted working-tree path match",
                    "excerpt": f"dirty path: {rel}",
                })
    log_cp = _git_cmd(broker.repo, ["log", "-n", "25", "--format=%H\t%s", "--no-color"])
    if log_cp and log_cp.returncode == 0:
        for row in log_cp.stdout.splitlines():
            if "\t" not in row:
                continue
            rev, subject = row.split("\t", 1)
            matched = [t for t in toks if t in subject.lower() or t in rev.lower()]
            if matched and authorized_git_revision_paths(broker, role, "context.find", rev):
                hits.append({
                    "_score": 7 + len(matched) * 4,
                    "source_type": "git",
                    "ref": f"wt:{worktree_id}:git:{rev}",
                    "revision": rev,
                    "sha256": rev,
                    "reason": f"git commit subject matched {', '.join(matched[:3])}",
                    "excerpt": redact(subject.strip())[:280],
                })
    return hits


def _open_ro_project_db(repo: Path) -> tuple[Any, sqlite3.Connection, str] | tuple[None, None, str | None]:
    sx = _load_sx_module()
    if sx is None:
        return None, None, None
    if not (repo / ".simpleide" / "project.db").is_file() and not (repo / ".simpleide" / "context.json").is_file():
        return None, None, None
    try:
        target = sx.store_root(repo)
    except ValueError as exc:
        return None, None, str(exc)
    db_path = target / ".simpleide" / "project.db"
    if not db_path.is_file():
        return None, None, f"project store missing: {db_path}"
    con = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    store_id = sx.identity(con)
    return sx, con, store_id


def _search_records(broker: Any, query: str, task: str | None) -> tuple[list[dict[str, Any]], str | None]:
    sx, con, info = _open_ro_project_db(broker.repo)
    if con is None:
        return [], info
    store_id = info or ""
    try:
        rows = sx.search(con, query, limit=15)
        hits: list[dict[str, Any]] = []
        for rank_idx, row in enumerate(rows):
            row_task = row["task"] or ""
            task_match = bool(task and row_task == task)
            digest = sha256_text(f"{row['title']}\n{row['body']}")
            excerpt_src = re.sub(r"\s+", " ", row["body"] or row["title"] or "").strip()
            hits.append({
                "_score": (20 if task_match else 8) + max(0, 10 - rank_idx),
                "source_type": "record",
                "ref": f"record:{store_id}:P{row['id']}",
                "store_id": store_id,
                "record_id": f"P{row['id']}",
                "kind": row["kind"],
                "task": row_task or None,
                "title": redact(row["title"] or "")[:140],
                "sha256": digest,
                "reason": f"project record ({row['kind']})" + (f" for task {task}" if task_match else ""),
                "excerpt": redact(excerpt_src)[:280],
            })
        return hits, None
    finally:
        con.close()


def context_find(broker: Any, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Bounded read-only search across current checkout (rg), Git, and SQLite project records."""
    query = str(args.get("query") or "").strip()
    if not query:
        raise ValueError("query must be a non-empty string")
    task = args.get("task")
    kinds_raw = args.get("kinds") or list(VALID_KINDS)
    kinds = [k for k in kinds_raw if k in VALID_KINDS] or list(VALID_KINDS)
    limit, max_bytes = _parse_budget(args)
    offset = max(0, int(args.get("cursor") or args.get("offset") or 0))

    broker.authority.tool(role, "context.find", target=broker.repo)
    wt = repo_identity(broker.repo)
    dirty = _dirty_paths(broker.repo)

    raw_hits: list[dict[str, Any]] = []
    warnings: list[str] = []
    if "code" in kinds:
        raw_hits.extend(_search_code(broker, role, query, wt["worktree_id"], dirty))
    if "git" in kinds:
        raw_hits.extend(_search_git(broker, role, query, wt["worktree_id"], dirty))
    if "record" in kinds:
        rec_hits, rec_err = _search_records(broker, query, str(task) if task else None)
        raw_hits.extend(rec_hits)
        if rec_err:
            warnings.append(rec_err)

    # Deduplicate by (ref, start_line) keeping highest score, then sort deterministically.
    deduped: dict[tuple[str, int], dict[str, Any]] = {}
    for hit in raw_hits:
        start = int((hit.get("range") or {}).get("start", 0))
        key = (hit["ref"], start)
        prev = deduped.get(key)
        if prev is None or hit["_score"] > prev["_score"]:
            deduped[key] = hit

    ranked = sorted(
        deduped.values(),
        key=lambda h: (-int(h["_score"]), h["ref"], int((h.get("range") or {}).get("start", 0))),
    )
    total_hits = len(ranked)
    page_candidates = ranked[offset : offset + limit]

    response: dict[str, Any] = {
        "query": query,
        "task": task,
        "kinds": kinds,
        "worktree": wt,
        "observation_time": _utc_now(),
        "hits": [],
        "total_hits": total_hits,
        "omitted_hits": max(0, total_hits - offset),
        "truncated": False,
        "next_cursor": None,
        "byte_budget": max_bytes,
    }
    if warnings:
        response["warnings"] = warnings

    included: list[dict[str, Any]] = []
    budget_truncated = False

    def _with_page(hits_list: list[dict[str, Any]], forced_truncated: bool = False) -> dict[str, Any]:
        next_idx = offset + len(hits_list)
        omitted = max(0, total_hits - next_idx)
        return _finalize_budgeted_response({
            **response,
            "hits": hits_list,
            "omitted_hits": omitted,
            "truncated": forced_truncated or omitted > 0,
            "next_cursor": str(next_idx) if omitted > 0 else None,
        })

    empty_page = _with_page([], forced_truncated=False)
    if empty_page["response_bytes"] > max_bytes:
        return _budget_too_small_response(max_bytes, empty_page["response_bytes"], wt["worktree_id"])

    for candidate in page_candidates:
        clean_hit = {k: v for k, v in candidate.items() if k != "_score"}
        trial = _with_page([*included, clean_hit])
        if trial["response_bytes"] <= max_bytes:
            included.append(clean_hit)
        else:
            if not included:
                for excerpt_cap in (120, 60, 24, 0):
                    trimmed = {**clean_hit, "excerpt": str(clean_hit.get("excerpt", ""))[:excerpt_cap]}
                    trial_trimmed = _with_page([trimmed], forced_truncated=True)
                    if trial_trimmed["response_bytes"] <= max_bytes:
                        included.append(trimmed)
                        break
            budget_truncated = True
            break

    if page_candidates and not included:
        first_clean = {k: v for k, v in page_candidates[0].items() if k != "_score"}
        min_first = _with_page([{**first_clean, "excerpt": ""}], forced_truncated=True)["response_bytes"]
        return _budget_too_small_response(max_bytes, min_first, wt["worktree_id"])

    return _with_page(included, forced_truncated=budget_truncated)


def parse_context_ref(ref: str, current_worktree_id: str, expected_worktree_id: str | None = None) -> tuple[str, str]:
    """Parse and validate worktree identity on a context.open ref."""
    if not isinstance(ref, str) or not ref.strip():
        raise ToolDenied("invalid context ref")
    raw = ref.strip()
    if expected_worktree_id and expected_worktree_id != current_worktree_id:
        raise ToolDenied("worktree identity mismatch: reference belongs to another worktree")
    if raw.startswith("wt:"):
        parts = raw.split(":", 2)
        if len(parts) != 3 or not parts[1]:
            raise ToolDenied("malformed worktree context ref")
        if parts[1] != current_worktree_id:
            raise ToolDenied("worktree identity mismatch: reference belongs to another worktree")
        raw = parts[2]
    if raw.startswith("file:"):
        return "file", raw[len("file:") :]
    if raw.startswith("git:"):
        return "git", raw[len("git:") :]
    if raw.startswith("record:"):
        return "record", raw[len("record:") :]
    raise ToolDenied(f"unsupported context ref: {ref}")


def _parse_range(args: dict[str, Any], default_span: int = 200) -> tuple[int, int, int]:
    rng = args.get("range") if isinstance(args.get("range"), dict) else {}
    start = max(1, int(args.get("start") if args.get("start") is not None else rng.get("start", 1)))
    end_raw = args.get("end") if args.get("end") is not None else rng.get("end")
    end = int(end_raw) if end_raw is not None else start + default_span - 1
    if end < start:
        end = start
    char_offset = max(0, int(args.get("char_offset") if args.get("char_offset") is not None else rng.get("char_offset", 0)))
    return start, end, char_offset


def context_open(broker: Any, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Reauthorize and open a bounded slice of a file, Git revision, or project record."""
    wt = repo_identity(broker.repo)
    kind, target_spec = parse_context_ref(
        args.get("ref", ""),
        wt["worktree_id"],
        expected_worktree_id=args.get("expected_worktree_id"),
    )
    _, max_bytes = _parse_budget(args)
    start, end, char_offset = _parse_range(args)
    expected_sha = args.get("expected_sha256") or args.get("expected_digest")

    if kind == "file":
        target = broker.safe_path(target_spec)
        try:
            broker.authority.tool(role, "context.open", target=target)
        except ContractDenied as exc:
            raise ToolDenied(str(exc)) from exc
        if not target.exists():
            raise ToolExecutionError("file_not_found", f"context target missing: {target_spec}")
        if target.is_dir():
            raise ToolExecutionError("is_a_directory", f"context target is a directory: {target_spec}")
        actual_sha = file_sha(target)
        if expected_sha and actual_sha != expected_sha:
            raise ToolExecutionError(
                "stale_content",
                f"content changed since discovery (expected {expected_sha[:12]}, actual {actual_sha[:12]})",
            )
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        clamped_end = min(len(lines), end)
        return _bounded_slice_response(
            ref=args["ref"],
            source_type="code",
            wt=wt,
            sha256=actual_sha,
            lines=lines,
            start=start,
            end=clamped_end,
            char_offset=char_offset,
            max_bytes=max_bytes,
            extra={"path": target.relative_to(broker.repo).as_posix()},
        )

    if kind == "git":
        if not re.fullmatch(r"[0-9a-fA-F]{4,40}", target_spec):
            raise ToolDenied("invalid git revision reference")
        auth_paths = authorized_git_revision_paths(broker, role, "context.open", target_spec)
        if not auth_paths:
            raise ToolDenied("git revision touches no authorized paths")
        cp = _git_cmd(broker.repo, ["show", "--stat", "--patch", "--no-color", target_spec, "--", *auth_paths], timeout=15)
        if not cp or cp.returncode != 0:
            raise ToolExecutionError("revision_not_found", f"git revision unavailable: {target_spec}")
        lines = cp.stdout.splitlines()
        return _bounded_slice_response(
            ref=args["ref"],
            source_type="git",
            wt=wt,
            sha256=target_spec,
            lines=lines,
            start=start,
            end=min(len(lines), end),
            char_offset=char_offset,
            max_bytes=max_bytes,
            extra={"revision": target_spec, "authorized_paths": auth_paths},
        )

    # kind == "record": "<store_id>:P<id>"
    try:
        broker.authority.tool(role, "context.open", target=broker.repo)
    except ContractDenied as exc:
        raise ToolDenied(str(exc)) from exc
    if ":" not in target_spec:
        raise ToolDenied("malformed record ref")
    ref_store_id, rec_token = target_spec.split(":", 1)
    if not re.fullmatch(r"P\d+", rec_token):
        raise ToolDenied("unsupported record identifier")
    rec_id = int(rec_token[1:])
    sx, con, store_info = _open_ro_project_db(broker.repo)
    if con is None:
        raise ToolExecutionError("store_unavailable", store_info or "project record store unavailable")
    try:
        if ref_store_id != store_info:
            raise ToolDenied("worktree store identity mismatch: reference belongs to another store")
        row = con.execute("SELECT * FROM rec WHERE id=?", (rec_id,)).fetchone()
        if row is None:
            raise ToolExecutionError("record_not_found", f"record not found: {rec_token}")
        actual_sha = sha256_text(f"{row['title']}\n{row['body']}")
        if expected_sha and actual_sha != expected_sha:
            raise ToolExecutionError(
                "stale_content",
                f"record changed since discovery (expected {expected_sha[:12]}, actual {actual_sha[:12]})",
            )
        text = f"# {row['kind']} {rec_token}: {row['title']}\n{row['body']}"
        lines = text.splitlines()
        return _bounded_slice_response(
            ref=args["ref"],
            source_type="record",
            wt=wt,
            sha256=actual_sha,
            lines=lines,
            start=start,
            end=min(len(lines), end),
            char_offset=char_offset,
            max_bytes=max_bytes,
            extra={"store_id": store_info, "record_id": rec_token, "kind": row["kind"], "task": row["task"]},
        )
    finally:
        con.close()


def _budget_too_small_response(max_bytes: int, min_required_bytes: int, worktree_id: str) -> dict[str, Any]:
    return _finalize_budgeted_response({
        "error": "budget_too_small",
        "byte_budget": max_bytes,
        "min_required_bytes": min_required_bytes,
        "worktree_id": worktree_id,
    })


def _finalize_budgeted_response(response: dict[str, Any]) -> dict[str, Any]:
    """Set response_bytes to the exact UTF-8 byte length of the final serialized JSON."""
    out = dict(response)
    out["response_bytes"] = 0
    for _ in range(3):
        size = _json_bytes(out)
        if out["response_bytes"] == size:
            break
        out["response_bytes"] = size
    return out


def _redact_preserving_lines(lines: list[str]) -> list[str]:
    """Redact secrets across line boundaries while preserving exact 1-based line count."""
    if not lines:
        return []
    text = "\n".join(lines)
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(
            lambda m: "\n".join("[REDACTED]" for _ in range(m.group(0).count("\n") + 1)),
            text,
        )
    return text.split("\n")


def _bounded_slice_response(
    *,
    ref: str,
    source_type: str,
    wt: dict[str, Any],
    sha256: str,
    lines: list[str],
    start: int,
    end: int,
    char_offset: int = 0,
    max_bytes: int,
    extra: dict[str, Any],
) -> dict[str, Any]:
    # Redact the full representation consistently before slicing while preserving original line numbers.
    redacted_lines = _redact_preserving_lines(lines)
    selected: list[str] = []
    if redacted_lines and start <= len(redacted_lines):
        for i in range(start, end + 1):
            if i == start and char_offset > 0:
                selected.append(redacted_lines[i - 1][char_offset:])
            else:
                selected.append(f"{i}\t{redacted_lines[i - 1]}")
    body = "\n".join(selected)
    base_response: dict[str, Any] = {
        "ref": ref,
        "source_type": source_type,
        "worktree": wt,
        "observation_time": _utc_now(),
        "sha256": sha256,
        "start": start,
        "end": end,
        "char_offset": char_offset,
        "continuation": char_offset > 0,
        "total_lines": len(redacted_lines),
        "content": "",
        "truncated": False,
        "next_range": None,
        "byte_budget": max_bytes,
        **extra,
    }
    span = max(1, end - start)

    def _build_page(content_text: str, truncated_flag: bool, next_rng: dict[str, Any] | None) -> dict[str, Any]:
        return _finalize_budgeted_response({
            **base_response,
            "content": content_text,
            "truncated": truncated_flag,
            "next_range": next_rng,
        })

    full_next = (
        {"start": end + 1, "end": min(len(redacted_lines), end + 1 + span), "char_offset": 0}
        if end < len(redacted_lines)
        else None
    )
    full_page = _build_page(body, end < len(redacted_lines), full_next)
    if full_page["response_bytes"] <= max_bytes:
        return full_page
    if not body:
        return _budget_too_small_response(max_bytes, full_page["response_bytes"], wt["worktree_id"])

    def _page_for_prefix_len(k: int) -> dict[str, Any] | None:
        prefix = body[:k]
        if "\n" in prefix:
            last_nl = prefix.rfind("\n")
            content_text = prefix[:last_nl]
            shown_lines = content_text.count("\n") + 1
            next_start = min(len(redacted_lines) + 1, start + shown_lines)
            next_char_offset = 0
        else:
            prefix_len = 0 if char_offset > 0 else len(f"{start}\t")
            emitted_chars = len(prefix) - prefix_len
            if emitted_chars <= 0:
                return None
            content_text = prefix
            next_start = start
            next_char_offset = char_offset + emitted_chars
        next_rng = (
            {
                "start": next_start,
                "end": min(len(redacted_lines), next_start + span),
                "char_offset": next_char_offset,
            }
            if next_start <= len(redacted_lines)
            else None
        )
        return _build_page(content_text, True, next_rng)

    min_k = (0 if char_offset > 0 else len(f"{start}\t")) + 1
    if min_k > len(body):
        return _budget_too_small_response(max_bytes, full_page["response_bytes"], wt["worktree_id"])
    min_page = _page_for_prefix_len(min_k)
    if min_page is None or min_page["response_bytes"] > max_bytes:
        needed = min_page["response_bytes"] if min_page is not None else full_page["response_bytes"]
        return _budget_too_small_response(max_bytes, needed, wt["worktree_id"])

    lo, hi = min_k, len(body)
    best_page = min_page
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = _page_for_prefix_len(mid)
        if candidate is not None and candidate["response_bytes"] <= max_bytes:
            best_page = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best_page


def _strip_dot_slash(value: str) -> str:
    s = value.replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def is_held_out_path(rel_path: str, held_out_patterns: tuple[str, ...] | list[str] = ()) -> bool:
    """Return True if rel_path matches any configured held-out pattern."""
    import fnmatch

    norm = _strip_dot_slash(rel_path)
    if not held_out_patterns:
        return False
    for pat in held_out_patterns:
        norm_pat = _strip_dot_slash(str(pat))
        if fnmatch.fnmatch(norm, norm_pat):
            return True
        if norm_pat.endswith("/**") and norm.startswith(norm_pat[:-2]):
            return True
    return False


def _record_current_sha(repo: Path, rec_token: str, expected_store_id: str | None) -> tuple[bool, str | None]:
    if not re.fullmatch(r"P\d+", str(rec_token or "")):
        return False, None
    rec_id = int(str(rec_token)[1:])
    _, con, store_info = _open_ro_project_db(repo)
    if con is None:
        return False, None
    try:
        if expected_store_id and store_info != expected_store_id:
            return False, None
        row = con.execute("SELECT title, body FROM rec WHERE id=?", (rec_id,)).fetchone()
        if row is None:
            return False, None
        return True, sha256_text(f"{row['title']}\n{row['body']}")
    finally:
        con.close()


def _git_revision_touched_paths(repo: Path, rev: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-fA-F]{4,40}", rev or ""):
        return []
    cp = _git_cmd(repo, ["diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "-z", rev])
    if not cp or cp.returncode != 0:
        return []
    return [p for p in cp.stdout.split("\0") if p]


def build_implementer_research_evidence(
    broker: Any,
    state: Any,
    run_id: str,
    *,
    held_out_paths: tuple[str, ...] | list[str] = (),
) -> dict[str, Any] | None:
    """Project researcher context.find/context.open receipts into bounded implementer references."""
    wt = repo_identity(broker.repo)
    rows = [
        row
        for row in state.completed_tool_operations(run_id)
        if row["role"] == "researcher" and row["tool"] in {"context.find", "context.open"}
    ]
    if not rows:
        return None

    refs_by_key: dict[tuple[str, int], dict[str, Any]] = {}

    def _can_implementer_read(rel_path: str) -> tuple[bool, Path | None]:
        if is_held_out_path(rel_path, held_out_paths):
            return False, None
        try:
            target = broker.safe_path(rel_path)
            broker.authority.tool("implementer", "filesystem.read", target=target)
        except (ToolDenied, ContractDenied):
            return False, None
        return True, target

    def _can_implementer_read_git(rev: str) -> tuple[bool, list[str]]:
        touched = _git_revision_touched_paths(broker.repo, rev)
        if not touched:
            try:
                broker.authority.tool("implementer", "filesystem.read", target=broker.repo)
                return True, []
            except ContractDenied:
                return False, []
        if any(not _can_implementer_read(p)[0] for p in touched):
            return False, []
        return True, touched

    def _add_ref(key: tuple[str, int], entry: dict[str, Any], *, prefer: bool = False) -> None:
        if key not in refs_by_key or prefer:
            refs_by_key[key] = entry

    for row in rows:
        try:
            saved = json.loads(row["result"])
        except (TypeError, ValueError):
            continue
        if not isinstance(saved, dict) or saved.get("error"):
            continue
        if (saved.get("worktree") or {}).get("worktree_id") != wt["worktree_id"]:
            continue

        result_hash = sha256_text(row["result"])
        op_id = row["operation_id"]

        if row["tool"] == "context.open":
            stype = saved.get("source_type")
            if stype == "code" and isinstance(saved.get("path"), str):
                rel = saved["path"]
                ok, target = _can_implementer_read(rel)
                if not ok or target is None:
                    continue
                stale = (not target.is_file()) or (file_sha(target) != saved.get("sha256"))
                start_l = int(saved.get("start", 1))
                end_l = int(saved.get("end", start_l))
                if not stale:
                    state.grant_receipt(run_id, "implementer", op_id, result_hash)
                entry: dict[str, Any] = {
                    "operation_ref": op_id,
                    "tool": "context.open",
                    "source_type": "code",
                    "ref": saved.get("ref"),
                    "path": rel,
                    "range": {"start": start_l, "end": end_l},
                    "sha256": saved.get("sha256"),
                    "stale": stale,
                    "requires_fresh_read": stale,
                    "reason": (
                        f"file changed since researcher read ({rel}); perform fresh read before editing"
                        if stale
                        else f"researcher opened {rel} lines {start_l}-{end_l}"
                    ),
                }
                if stale:
                    entry["fresh_read"] = {
                        "tool": "filesystem.read",
                        "arguments": {"path": rel, "start": start_l, "end": end_l},
                    }
                else:
                    entry["expand_receipt"] = {
                        "tool": "filesystem.read",
                        "arguments": {"operation_ref": op_id, "offset": 0, "limit": 2000},
                    }
                _add_ref((str(saved.get("ref")), start_l), entry, prefer=True)
            elif stype == "git":
                auth_paths = saved.get("authorized_paths") or []
                if not auth_paths or any(not _can_implementer_read(p)[0] for p in auth_paths):
                    continue
                state.grant_receipt(run_id, "implementer", op_id, result_hash)
                _add_ref(
                    (str(saved.get("ref")), 0),
                    {
                        "operation_ref": op_id,
                        "tool": "context.open",
                        "source_type": "git",
                        "ref": saved.get("ref"),
                        "revision": saved.get("revision"),
                        "sha256": saved.get("sha256"),
                        "stale": False,
                        "requires_fresh_read": False,
                        "reason": f"researcher opened git revision {saved.get('revision', '')[:12]}",
                        "expand_receipt": {
                            "tool": "filesystem.read",
                            "arguments": {"operation_ref": op_id, "offset": 0, "limit": 2000},
                        },
                    },
                    prefer=True,
                )
            elif stype == "record":
                try:
                    broker.authority.tool("implementer", "filesystem.read", target=broker.repo)
                except ContractDenied:
                    continue
                rec_ok, actual_sha = _record_current_sha(
                    broker.repo,
                    str(saved.get("record_id") or ""),
                    saved.get("store_id"),
                )
                stale = (not rec_ok) or (actual_sha != saved.get("sha256"))
                if not stale:
                    state.grant_receipt(run_id, "implementer", op_id, result_hash)
                rec_entry: dict[str, Any] = {
                    "operation_ref": op_id,
                    "tool": "context.open",
                    "source_type": "record",
                    "ref": saved.get("ref"),
                    "record_id": saved.get("record_id"),
                    "store_id": saved.get("store_id"),
                    "sha256": saved.get("sha256"),
                    "stale": stale,
                    "requires_fresh_read": stale,
                    "reason": (
                        f"project record {saved.get('record_id')} changed since researcher read"
                        if stale
                        else f"researcher opened project record {saved.get('record_id')}"
                    ),
                }
                if not stale:
                    rec_entry["expand_receipt"] = {
                        "tool": "filesystem.read",
                        "arguments": {"operation_ref": op_id, "offset": 0, "limit": 2000},
                    }
                _add_ref((str(saved.get("ref")), 0), rec_entry, prefer=True)
        elif row["tool"] == "context.find":
            hits = saved.get("hits")
            if not isinstance(hits, list):
                continue
            all_hits_safe = True
            for hit in hits:
                if not isinstance(hit, dict):
                    all_hits_safe = False
                    break
                stype = hit.get("source_type")
                if stype == "code" and isinstance(hit.get("path"), str):
                    if not _can_implementer_read(hit["path"])[0]:
                        all_hits_safe = False
                        break
                elif stype == "git":
                    if isinstance(hit.get("path"), str):
                        if not _can_implementer_read(hit["path"])[0]:
                            all_hits_safe = False
                            break
                    elif isinstance(hit.get("revision"), str):
                        if not _can_implementer_read_git(hit["revision"])[0]:
                            all_hits_safe = False
                            break
                    else:
                        all_hits_safe = False
                        break
                elif stype == "record":
                    try:
                        broker.authority.tool("implementer", "filesystem.read", target=broker.repo)
                    except ContractDenied:
                        all_hits_safe = False
                        break
                    rec_ok, _ = _record_current_sha(broker.repo, str(hit.get("record_id") or ""), hit.get("store_id"))
                    if not rec_ok:
                        all_hits_safe = False
                        break
                else:
                    all_hits_safe = False
                    break

            if all_hits_safe:
                state.grant_receipt(run_id, "implementer", op_id, result_hash)

            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                stype = hit.get("source_type")
                if stype == "code" and isinstance(hit.get("path"), str):
                    rel = hit["path"]
                    ok, target = _can_implementer_read(rel)
                    if not ok or target is None:
                        continue
                    stale = (not target.is_file()) or (file_sha(target) != hit.get("sha256"))
                    rng = hit.get("range") or {"start": 1, "end": 40}
                    start_l = int(rng.get("start", 1))
                    end_l = int(rng.get("end", start_l))
                    reason = str(hit.get("reason") or f"researcher matched {rel}")
                    if stale:
                        reason = f"file changed since researcher search ({rel}); perform fresh read before editing"
                    entry = {
                        "operation_ref": op_id,
                        "tool": "context.find",
                        "source_type": "code",
                        "ref": hit.get("ref"),
                        "path": rel,
                        "range": {"start": start_l, "end": end_l},
                        "sha256": hit.get("sha256"),
                        "stale": stale,
                        "requires_fresh_read": stale,
                        "reason": reason,
                        "fresh_read": {
                            "tool": "filesystem.read",
                            "arguments": {"path": rel, "start": start_l, "end": end_l},
                        },
                    }
                    if all_hits_safe and not stale:
                        entry["expand_receipt"] = {
                            "tool": "filesystem.read",
                            "arguments": {"operation_ref": op_id, "offset": 0, "limit": 2000},
                        }
                    _add_ref((str(hit.get("ref")), start_l), entry, prefer=False)
                elif stype == "record":
                    try:
                        broker.authority.tool("implementer", "filesystem.read", target=broker.repo)
                    except ContractDenied:
                        continue
                    rec_ok, actual_sha = _record_current_sha(broker.repo, str(hit.get("record_id") or ""), hit.get("store_id"))
                    stale = (not rec_ok) or (actual_sha != hit.get("sha256"))
                    rec_entry = {
                        "operation_ref": op_id,
                        "tool": "context.find",
                        "source_type": "record",
                        "ref": hit.get("ref"),
                        "record_id": hit.get("record_id"),
                        "store_id": hit.get("store_id"),
                        "sha256": hit.get("sha256"),
                        "stale": stale,
                        "requires_fresh_read": stale,
                        "reason": (
                            f"project record {hit.get('record_id')} changed since researcher search"
                            if stale
                            else str(hit.get("reason") or f"researcher matched record {hit.get('record_id')}")
                        ),
                    }
                    if all_hits_safe and not stale:
                        rec_entry["expand_receipt"] = {
                            "tool": "filesystem.read",
                            "arguments": {"operation_ref": op_id, "offset": 0, "limit": 2000},
                        }
                    _add_ref((str(hit.get("ref")), 0), rec_entry, prefer=False)

    refs = list(refs_by_key.values())[:12]
    if not refs:
        return None
    return {
        "worktree": wt,
        "references": refs,
        "follow_up_budget": {
            "max_follow_ups": 1,
            "instruction": (
                "Reuse supplied references and expand_receipt without repeating researcher search. "
                "When stale=true or requires_fresh_read=true, run fresh_read (filesystem.read) before editing. "
                "Use at most one targeted follow-up lookup if a required definition or caller is missing."
            ),
        },
    }
