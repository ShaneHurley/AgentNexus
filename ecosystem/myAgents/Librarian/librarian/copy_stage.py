"""Pure, zero-dependency Markdown relative link and image extractor/rewriter."""

from __future__ import annotations

import posixpath
import re
from urllib.parse import quote, unquote

_EXTERNAL_SCHEMES = ("http:", "https:", "mailto:", "data:", "tel:")
_FENCE_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")


def _is_external_or_fragment(target: str) -> bool:
    stripped = target.strip()
    if not stripped or stripped.startswith("#"):
        return True
    lower = stripped.lower()
    return any(lower.startswith(scheme) for scheme in _EXTERNAL_SCHEMES)


def _split_target_fragment(raw_target: str) -> tuple[str, str]:
    hash_idx = raw_target.find("#")
    if hash_idx == -1:
        return raw_target, ""
    return raw_target[:hash_idx], raw_target[hash_idx:]


def _scan_inline_code_end(line: str, start: int) -> int | None:
    """Return index just after matching closing backticks, or None if unmatched."""
    n = len(line)
    tick_end = start
    while tick_end < n and line[tick_end] == "`":
        tick_end += 1
    tick_len = tick_end - start
    i = tick_end
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            if j - i == tick_len:
                return j
            i = j
        else:
            i += 1
    return None


def _scan_link_target(line: str, open_paren: int) -> tuple[int, int] | None:
    """Given index of '(', return (target_start, target_end) or None."""
    n = len(line)
    i = open_paren + 1
    while i < n and line[i] in (" ", "\t"):
        i += 1
    target_start = i
    depth = 0
    while i < n:
        ch = line[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "(":
            depth += 1
            i += 1
            continue
        if ch == ")":
            if depth == 0:
                target_end = i
                # Trim trailing whitespace before closing paren
                while target_end > target_start and line[target_end - 1] in (" ", "\t"):
                    target_end -= 1
                return target_start, target_end
            depth -= 1
            i += 1
            continue
        i += 1
    return None


def _extract_links_from_line(
    line: str, line_no: int, line_offset: int
) -> list[dict]:
    results: list[dict] = []
    n = len(line)
    i = 0
    while i < n:
        ch = line[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "`":
            code_end = _scan_inline_code_end(line, i)
            if code_end is not None:
                i = code_end
                continue
            i += 1
            continue
        is_image = False
        bracket_start = -1
        if ch == "!" and i + 1 < n and line[i + 1] == "[":
            is_image = True
            bracket_start = i + 1
        elif ch == "[":
            bracket_start = i
        if bracket_start != -1:
            # Find matching ']', skipping inline code and escapes
            j = bracket_start + 1
            depth = 1
            while j < n and depth > 0:
                c = line[j]
                if c == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c == "`":
                    code_end = _scan_inline_code_end(line, j)
                    if code_end is not None:
                        j = code_end
                        continue
                elif c == "[":
                    depth += 1
                elif c == "]":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if depth == 0 and j + 1 < n and line[j + 1] == "(":
                span = _scan_link_target(line, j + 1)
                if span is not None:
                    t_start, t_end = span
                    raw_target = line[t_start:t_end]
                    if raw_target and not _is_external_or_fragment(raw_target):
                        path_part, fragment = _split_target_fragment(raw_target)
                        results.append(
                            {
                                "line": line_no,
                                "start_char": line_offset + t_start,
                                "end_char": line_offset + t_end,
                                "raw_target": raw_target,
                                "path_part": path_part,
                                "fragment": fragment,
                                "is_image": is_image,
                            }
                        )
                    i = t_end + 1
                    # Advance past closing ')'
                    while i < n and line[i] in (" ", "\t"):
                        i += 1
                    if i < n and line[i] == ")":
                        i += 1
                    continue
        i += 1
    return results


def extract_links(text: str) -> list[dict]:
    """Extract relative inline Markdown links and images from text.

    Skips fenced code blocks (``` or ~~~), inline code spans (`...`),
    external URLs (http:, https:, mailto:, data:, tel:), and pure
    fragment links (#anchor).
    """
    links: list[dict] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    offset = 0

    for line_no, line in enumerate(text.splitlines(keepends=True), start=1):
        match = _FENCE_RE.match(line)
        if match:
            marker = match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                in_fence = False
                fence_char = ""
                fence_len = 0
            offset += len(line)
            continue

        if not in_fence:
            links.extend(_extract_links_from_line(line, line_no, offset))

        offset += len(line)

    return links


def _norm_rel(path: str) -> str:
    return posixpath.normpath(path.replace("\\", "/"))


def rewrite_links(
    text: str,
    current_old_rel: str,
    current_new_rel: str,
    move_map: dict[str, str],
) -> tuple[str, list[dict]]:
    """Rewrite relative Markdown links/images after moving files.

    Returns (new_text, diagnostics) where each diagnostic is a dict with:
        {line, raw_target, status, new_target}
    and status is one of: "rewritten", "unchanged", "unresolved", "escaped".
    """
    links = extract_links(text)
    if not links:
        return text, []

    old_dir = posixpath.dirname(_norm_rel(current_old_rel))
    new_dir = posixpath.dirname(_norm_rel(current_new_rel))
    norm_move_map = {_norm_rel(k): _norm_rel(v) for k, v in move_map.items()}

    diagnostics: list[dict] = []
    replacements: list[tuple[int, int, str]] = []

    for link in links:
        raw_target = link["raw_target"]
        path_part = link["path_part"]
        fragment = link["fragment"]
        was_encoded = "%" in path_part

        decoded_path = unquote(path_part)
        if decoded_path.startswith("/"):
            diagnostics.append(
                {
                    "line": link["line"],
                    "raw_target": raw_target,
                    "status": "escaped",
                    "new_target": raw_target,
                }
            )
            continue

        resolved_old = _norm_rel(posixpath.join(old_dir, decoded_path))
        if resolved_old == ".." or resolved_old.startswith("../"):
            diagnostics.append(
                {
                    "line": link["line"],
                    "raw_target": raw_target,
                    "status": "escaped",
                    "new_target": raw_target,
                }
            )
            continue

        if resolved_old not in norm_move_map:
            diagnostics.append(
                {
                    "line": link["line"],
                    "raw_target": raw_target,
                    "status": "unresolved",
                    "new_target": raw_target,
                }
            )
            continue

        target_new_rel = norm_move_map[resolved_old]
        rel_dir = new_dir if new_dir else "."
        recomputed = posixpath.relpath(target_new_rel, start=rel_dir)

        if decoded_path.endswith("/") and not recomputed.endswith("/"):
            recomputed += "/"
        if was_encoded or " " in recomputed:
            recomputed = quote(recomputed, safe="/-_.~")

        new_target = recomputed + fragment
        status = "unchanged" if new_target == raw_target else "rewritten"

        diagnostics.append(
            {
                "line": link["line"],
                "raw_target": raw_target,
                "status": status,
                "new_target": new_target,
            }
        )
        if status == "rewritten":
            replacements.append((link["start_char"], link["end_char"], new_target))

    if not replacements:
        return text, diagnostics

    # Apply replacements from end to start so offsets stay valid.
    new_text = text
    for start, end, replacement in reversed(replacements):
        new_text = new_text[:start] + replacement + new_text[end:]

    return new_text, diagnostics


def load_exclusive_renamer():
    """Return (from_fd, from_name, to_fd, to_name) -> None: a rename that never replaces a name.

    The system C library provides it, so an installed package needs no compiler.
    """
    import ctypes
    import errno
    import os
    import sys
    from .common import Error

    lib = ctypes.CDLL(None, use_errno=True)
    # macOS renameatx_np(RENAME_EXCL), Linux renameat2(RENAME_NOREPLACE).
    symbol, flag = ("renameatx_np", 0x4) if sys.platform == "darwin" else ("renameat2", 0x1)
    try:
        fn = getattr(lib, symbol)
    except AttributeError:
        raise Error("UNAVAILABLE", "This system has no rename that refuses to overwrite") from None
    fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    fn.restype = ctypes.c_int

    def rename_exclusive(from_fd: int, from_name: str, to_fd: int, to_name: str) -> None:
        ctypes.set_errno(0)
        if fn(from_fd, os.fsencode(from_name), to_fd, os.fsencode(to_name), flag) != 0:
            err = ctypes.get_errno()
            if err == errno.EEXIST:
                raise Error("CONFLICT", f"Destination {to_name!r} already exists; refusing overwrite")
            if err in (errno.ENOTSUP, errno.EINVAL):
                raise Error("UNAVAILABLE", "Filesystem does not support an atomic publish without overwrite")
            raise Error("UNAVAILABLE", f"Atomic exclusive rename failed: {os.strerror(err)}")

    return rename_exclusive


def check_copy(root, rows, verify=None, timeout=900) -> dict:
    """Check a finished copy before it gets its public name. Raises when it is not usable.

    `verify` is a command the owner supplies. It runs in a throwaway duplicate, so whatever it
    writes never reaches the copy.
    """
    import ast
    import json
    import os
    from pathlib import Path
    import shlex
    import shutil
    import subprocess
    import tempfile
    from urllib.parse import unquote
    from .common import Error, require

    root = Path(root)
    on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    require(on_disk == {r["dst"] for r in rows}, "STALE", "The staged copy does not hold exactly the planned files")
    syntax, links_checked, broken = [], 0, []
    for name in sorted(on_disk):
        path = root / name
        lower = name.lower()
        try:
            if lower.endswith(".py"):
                ast.parse(path.read_bytes())
            elif lower.endswith("package.json"):
                json.loads(path.read_text(encoding="utf-8"))
            elif lower.endswith((".md", ".markdown")):
                for link in extract_links(path.read_text(encoding="utf-8")):
                    links_checked += 1
                    target = unquote(link["path_part"].split("?", 1)[0])
                    if not (path.parent / target).exists():
                        broken.append({"path": name, "line": link["line"], "target": link["raw_target"]})
        except (SyntaxError, ValueError, RecursionError):
            syntax.append(name)
    result = {"files": len(on_disk), "links_checked": links_checked, "broken_links": broken,
              "unparsable_files": syntax, "command": None}
    if verify:
        try:
            command = shlex.split(verify)
        except ValueError:
            raise Error("INVALID", "The verify command could not be read") from None
        require(command, "INVALID", "The verify command is empty")
        with tempfile.TemporaryDirectory(prefix="nexus-verify-") as scratch:
            trial = Path(scratch).resolve() / "copy"
            shutil.copytree(root, trial)
            env = {k: v for k, v in os.environ.items() if not k.startswith("LIBRARIAN_") and k != "PYTHONPATH"}
            try:
                done = subprocess.run(command, cwd=trial, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                      text=True, errors="replace", timeout=timeout, check=False)
            except FileNotFoundError:
                raise Error("NOT_FOUND", f"Verify command not found: {command[0]}") from None
            except subprocess.TimeoutExpired:
                raise Error("UNAVAILABLE", f"Verify command did not finish in {timeout} seconds") from None
        tail = (done.stdout + done.stderr)[-1500:]
        require(done.returncode == 0, "DENIED", f"Verify command failed with exit code {done.returncode}. "
                f"Nothing was published. Last output: {tail}")
        result["command"] = {"run": verify, "exit_code": 0, "output_tail": tail}
    return result


def stage_and_publish_copy(
    db,
    ws,
    project: str,
    plan,
    *,
    approve: str | None = None,
    ledger_store=None,
    exclusive_renamer=None,
    verify: str | None = None,
) -> dict:
    """Preview or atomically publish an organized working copy from a CopyPlanV1.

    - Without `approve`: creates a digest- and epoch-bound one-use approval in
      RestrictionLedger and records an `output_reviews` preview row. Nothing
      is created at `plan.destination`.
    - With `approve`: consumes the approval atomically, stages the complete tree
      on the same filesystem volume in a private 0o700 temp directory, rewrites
      relative Markdown links, re-verifies every SHA-256 and secret blocker,
      journals to `output_journal`, and publishes via `renameatx_np(..., RENAME_EXCL)`.
      Original project files are never modified.
    """
    from datetime import datetime, timedelta, timezone
    import hashlib
    import os
    from pathlib import Path
    import shutil
    import tempfile
    from . import ledger, scope, store
    from . import config, privacy, scan
    from .common import Error, digest, require, uid, utc
    from .copy_plan import _check_file_content, _normalize_rel_path, link_map, manifest_line, render_output

    resolved_pid = plan.project_key.split(":", 1)[1]
    dest = Path(plan.destination).resolve(strict=False)
    require(not store.overlap(ws.home.resolve(), dest), "DENIED", "Destination overlaps application state")
    require(not store.overlap(ws.path.resolve(), dest), "DENIED", "Destination overlaps original project root")
    require(not os.path.lexists(dest), "CONFLICT", "Destination already exists; refusing overwrite")

    blocking_issues = [u for u in plan.unresolved if u.get("code") not in ("link_unresolved",)]
    if blocking_issues:
        first = blocking_issues[0]
        raise Error("DENIED", f"Copy plan has blocking issues: {first.get('code')} in "
                    f"{first.get('path') or first.get('key') or 'the plan'}, {len(blocking_issues)} in total. "
                    "Run copy-plan to see them all.")
    require(plan.rows, "NOT_FOUND", "The plan holds no files. Nothing to copy.")

    reg = ledger_store if ledger_store is not None else ledger.workspace_ledger(ws)
    head = reg.head()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")

    if not approve:
        appr = reg.create_approval(
            subject="owner",
            action="copy-apply",
            destination=str(dest),
            selection_digest=plan.inventory_digest,
            output_digest=plan.output_manifest_digest,
            expires_at=expires_at,
        )
        if scope._has_table(db, "output_reviews"):
            db.execute(
                "INSERT INTO output_reviews(id, kind, binding, subject, expiry, state) VALUES(?,?,?,?,?,?)",
                (appr["approval_id"], plan.profile, plan.output_manifest_digest,
                 f"{ws.name}:{resolved_pid}", expires_at, "pending"),
            )
        return {
            "written": False,
            "approval": appr["approval_id"],
            "policy_epoch": appr["policy_epoch"],
            "restriction_seq": appr["restriction_seq"],
            "plan": plan.to_dict(),
        }

    # Apply mode: verify output_reviews binding (profile/project/digest) and consume approval.
    if scope._has_table(db, "output_reviews"):
        rev_row = db.execute(
            "SELECT kind, binding, subject, state FROM output_reviews WHERE id=?",
            (approve,),
        ).fetchone()
        if rev_row is not None:
            require(rev_row["state"] == "pending", "CONFLICT", "Output review already used")
            require(rev_row["kind"] == plan.profile, "STALE",
                    "Approval profile differs from requested copy profile")
            require(rev_row["subject"] == f"{ws.name}:{resolved_pid}", "STALE",
                    "Approval project differs from requested project")
            require(rev_row["binding"] == plan.output_manifest_digest, "STALE",
                    "Approval digest differs from planned output")
    consumed = reg.consume_approval(
        approve,
        expected_output_digest=plan.output_manifest_digest,
        expected_destination=str(dest),
        expected_action="copy-apply",
        expected_subject="owner",
        expected_selection_digest=plan.inventory_digest,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    parent_stat = os.stat(dest.parent)
    parent_identity = f"{parent_stat.st_dev}:{parent_stat.st_ino}"

    renamer = exclusive_renamer if exclusive_renamer is not None else load_exclusive_renamer()
    options = plan.options or {}
    include = tuple(options.get("include") or ())
    move_map = link_map(plan.rows)
    rules = privacy.active_redaction_rules(db, project_id=resolved_pid)
    op_id = uid()
    stage_dir = Path(tempfile.mkdtemp(prefix=".nexus-copy-", dir=dest.parent))
    published = False
    try:
        os.chmod(stage_dir, 0o700)
        stage_stat = os.stat(stage_dir)
        require(stage_stat.st_dev == parent_stat.st_dev, "UNAVAILABLE",
                "Staging directory is not on the same volume as destination")
        stage_identity = f"{stage_stat.st_dev}:{stage_stat.st_ino}"

        if scope._has_table(db, "output_journal"):
            db.execute(
                """INSERT INTO output_journal(op_id, approval_id, parent_identity, target, stage_identity, manifest_digest, phase)
                   VALUES(?,?,?,?,?,?,'staging')""",
                (op_id, approve, parent_identity, str(dest), stage_identity, plan.output_manifest_digest),
            )

        out_hasher = hashlib.sha256()
        files_written = 0
        with ws.source() as source:
            scan._managed_exclusions(db, ws, source)
            source.also_allow = lambda path: config.copyable_path(path, include)
            for row in plan.rows:
                src_rel = _normalize_rel_path(row["src"])
                dst_rel = _normalize_rel_path(row["dst"])
                _, actual, raw = source.read(src_rel, capture=True)
                require(actual == row["src_sha256"], "STALE", f"Source file changed before publish: {src_rel}")
                out_raw, _ = render_output(raw, src_rel, dst_rel, move_map,
                                           home_paths=options.get("home_paths", "block"))
                blockers = [b for b in _check_file_content(db, ws, resolved_pid, dst_rel, out_raw, plan.profile,
                                                           include=include, rules=rules)
                            if b["code"] not in row["accepted"]]
                require(not blockers, "DENIED", f"Staged file blocked by {plan.profile} policy: {dst_rel}")
                out_sha = digest(out_raw)
                require(out_sha == row["out_sha256"], "STALE", f"Staged digest mismatch for {dst_rel}")
                out_hasher.update(manifest_line(dst_rel, out_sha, row["mode"]))
                target_file = stage_dir / dst_rel
                target_file.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(target_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(out_raw)
                    fh.flush()
                    os.fchmod(fh.fileno(), int(row["mode"], 8))
                    os.fsync(fh.fileno())
                files_written += 1

        require(out_hasher.hexdigest() == plan.output_manifest_digest, "STALE",
                "Staged manifest digest does not match approved plan")

        verification = check_copy(stage_dir, plan.rows, verify)

        if scope._has_table(db, "output_journal"):
            db.execute("UPDATE output_journal SET phase='staged' WHERE op_id=?", (op_id,))

        # Atomically publish directory with RENAME_EXCL (never overwrites an existing name).
        parent_fd = os.open(dest.parent, os.O_RDONLY)
        try:
            renamer(parent_fd, stage_dir.name, parent_fd, dest.name)
            os.fsync(parent_fd)
            published = True
        finally:
            os.close(parent_fd)

        if scope._has_table(db, "output_journal"):
            db.execute("UPDATE output_journal SET phase='published' WHERE op_id=?", (op_id,))
        if scope._has_table(db, "output_reviews"):
            db.execute("UPDATE output_reviews SET state='published' WHERE id=?", (approve,))

        return {
            "written": True,
            "op_id": op_id,
            "approval": approve,
            "destination": str(dest),
            "files_written": files_written,
            "left_out": len(plan.left_out),
            "warnings": plan.warnings,
            "verification": verification,
            "manifest_digest": plan.output_manifest_digest,
            "policy_epoch": consumed["policy_epoch"],
            "restriction_seq": consumed["restriction_seq"],
            "published_at": utc(),
        }
    except BaseException:
        if scope._has_table(db, "output_journal") and not published:
            db.execute("UPDATE output_journal SET phase='aborted' WHERE op_id=?", (op_id,))
        raise
    finally:
        if not published and stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
