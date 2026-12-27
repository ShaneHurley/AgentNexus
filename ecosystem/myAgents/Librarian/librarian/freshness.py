"""Shared validation of handoff and test-observation dependencies."""
import hmac
import os
import secrets
import time

from .access import is_environment_file
from .common import Error, fingerprint, require
from .scope import path_in_project, project_key, project_roots_at
from .search import member_rows, needs_retained_bytes, verify


LOCK_NAMES = {"requirements.txt", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml",
              "go.sum", "gradle.lockfile", "package.resolved"}


MANIFEST_NAMES = {"pyproject.toml", "setup.py", "setup.cfg", "pipfile", "package.json", "cargo.toml",
                  "go.mod", "gemfile", "build.gradle", "build.gradle.kts", "settings.gradle", "pom.xml",
                  "package.swift", "composer.json", "makefile", "cmakelists.txt", "tox.ini", "pytest.ini",
                  "noxfile.py", "conftest.py", "dockerfile", "tsconfig.json"}


def is_dependency_file(path):
    """True for files that pin what a test run used. These must be readable to vouch for a result."""
    name = path.rsplit("/", 1)[-1].casefold()
    return name.endswith((".lock", ".lockb")) or name in LOCK_NAMES or (
        name.startswith("requirements") and name.endswith(".txt"))


def handoff_freshness(db, ws, row, generation, latest):
    import json

    refs = json.loads(row["refs"])
    changed, inaccessible = [], []
    # The same rule search uses: a generation whose files are untouched is checked against them.
    live = not needs_retained_bytes(db, generation, latest)
    with ws.source() as source:
        for ref in refs:
            member = db.execute("""SELECT m.*,r.sha256,r.blob FROM visible_members m
              JOIN revisions r USING(rev) WHERE m.g=? AND m.doc=? AND m.status='indexed'""",
                                (generation, ref["document_id"])).fetchone()
            if not member or (member["rev"], member["path"], member["sha256"]) != (
                ref["revision_id"], ref["path"], ref["sha256"]
            ):
                changed.append(ref["path"])
                continue
            if live:
                try:
                    _, sha, _ = source.read(member["path"], capture=False)
                except OSError:
                    # Missing, unreadable, or a parent folder that is now a file.
                    changed.append(ref["path"])
                except Error as error:
                    if error.code == "DENIED":
                        # A link, or a path since excluded. It stays unread and is reported.
                        inaccessible.append(ref["path"])
                    elif error.code not in ("STALE", "UNAVAILABLE"):
                        raise
                    changed.append(ref["path"])
                else:
                    if sha != member["sha256"]:
                        changed.append(ref["path"])
            else:
                try:
                    verify(ws, source, member, True)
                except Error as error:
                    if error.code != "NOT_FOUND":
                        raise
                    changed.append(ref["path"])
    result = {"status": "changed" if changed else "verified" if refs else "unverified_intent",
              "reason": "handoff_references_changed" if changed else None if refs else "unverified_intent",
              "paths": changed,
              "supporting_revisions": [ref["revision_id"] for ref in refs],
              "last_verified_generation": generation if not changed and refs else None}
    if inaccessible:
        result["inaccessible"] = inaccessible
    return result


def fingerprint_key(ws):
    """A per-workspace key, so no recorded digest can be used to guess a short secret on its own."""
    path = ws.directory / "fingerprint.key"
    if not path.is_file() or path.stat().st_size != 32:
        # Callers hold the writer lock. Writing aside and renaming never leaves half a key.
        pending = ws.directory / f"fingerprint.key.{os.getpid()}"
        pending.unlink(missing_ok=True)
        with os.fdopen(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(secrets.token_bytes(32))
        os.replace(pending, path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        key = stream.read(64)
    require(len(key) == 32, "INTERNAL", "Fingerprint key is damaged")
    return key


def is_manifest(path):
    return path.rsplit("/", 1)[-1].casefold() in MANIFEST_NAMES


def input_digest(db, ws, generation, dependencies=None, project=None, newest=None):
    """Fingerprint the live inputs of a test, or None when they cannot all be accounted for.

    Declared dependencies never stand alone: lockfiles, build manifests and tool configuration in
    the project and at the workspace root are always included. newest, when given, receives the
    modification time of every input read.
    """
    rows = {row["path"]: row for row in member_rows(db, generation)}
    deps = {row["path"]: row for row in db.execute(
        "SELECT path, sha256, size, status FROM visible_dependencies WHERE g=?", (generation,)
    )}
    hashed_deps = {path: row for path, row in deps.items() if row["status"] == "hashed"}
    oversized_deps = {path for path, row in deps.items() if row["status"] == "oversized"}
    roots = project_roots_at(db, generation)
    key = None

    def within(path):
        return project is None or "/" not in path or path_in_project(path, project, roots)

    def read(source, path):
        st, sha, _ = source.read(path, capture=False)
        if newest is not None:
            newest.append(st.st_mtime_ns)
        return sha

    def read_hidden(source, path):
        nonlocal key
        found = source.read_version(path)
        if found is None:
            return None
        if newest is not None:
            newest.append(found[0].st_mtime_ns)
        key = key or fingerprint_key(ws)
        return hmac.new(key, found[1].encode(), "sha256").hexdigest()

    def hidden(path, reason):
        return reason == "excluded" and is_environment_file(path.rsplit("/", 1)[-1]) and within(path)

    if dependencies is not None:
        selected = set(dependencies)
        available = {path: row["sha256"] for path, row in rows.items()}
        available.update({path: row["sha256"] for path, row in hashed_deps.items()})
        if not selected <= available.keys():
            return None
        observed = []
        with ws.source() as source:
            try:
                for path in sorted(selected):
                    sha = read(source, path)
                    if sha != available[path]:
                        return None
                    observed.append((path, sha))
                for path, _, reason in source.walk():
                    if reason == "unreadable-subtree":
                        return None
                    if hidden(path, reason) and not source.suppressed(path):
                        sha = read_hidden(source, path)
                        if sha:
                            observed.append((path, sha))
                    elif (not reason and path not in selected and within(path)
                            and (is_dependency_file(path) or is_manifest(path))):
                        observed.append((path, read(source, path)))
            except (Error, OSError):
                return None
        return fingerprint(sorted(observed))

    if project is None:
        expected = {path: row["sha256"] for path, row in rows.items()}
        expected.update({path: row["sha256"] for path, row in hashed_deps.items()})
    else:
        # Ownership only: what a handoff references never decides which files a test depends on.
        expected = {path: row["sha256"] for path, row in rows.items()
                    if project_key(db, path, generation) == project}
        expected.update({
            path: row["sha256"]
            for path, row in hashed_deps.items()
            if path_in_project(path, project, roots) or "/" not in path
        })

    observed, extra = [], []
    with ws.source() as source:
        for path, st, reason in source.walk():
            if reason == "unreadable-subtree":
                return None
            in_scope = within(path)
            if hidden(path, reason) and not source.suppressed(path):
                try:
                    sha = read_hidden(source, path)
                except (Error, OSError):
                    return None
                if sha:
                    extra.append((path, sha))
            if reason:
                continue
            if path in oversized_deps and path not in expected:
                if not in_scope:
                    continue
                if is_dependency_file(path):
                    return None
                # Too large to hash. Size and timestamps still show that it was written to.
                extra.append((path, f"{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}:{st.st_ino}"))
                continue
            if path not in expected:
                if project is not None and (path in rows or path in deps):
                    continue
                return None
            try:
                sha = read(source, path)
            except (Error, OSError):
                return None
            if sha != expected[path]:
                return None
            observed.append((path, sha))
    if {path for path, _ in observed} != set(expected):
        return None
    return fingerprint(sorted(observed + extra))


def inventory(db, ws, generation, project=None, max_entries=20000, seconds=1.0, max_rehashes=200):
    """Compare names and file metadata with the last scan, within fixed limits.

    This is not a content check. "unknown" with incomplete=True means the comparison
    exceeded a budget or hit an unreadable source and invalidates complete validation (R07).
    """
    total = db.execute("SELECT count(*) FROM visible_members WHERE g=?", (generation,)).fetchone()[0]
    if total > max_entries:
        return {"level": "unknown", "incomplete": True, "reason": "entry_budget_exceeded",
                "entries": total, "max_entries": max_entries}
    members = {row["path"]: row for row in db.execute(
        """SELECT m.path,m.device,m.inode,m.mtime_ns,m.ctime_ns,m.status,r.sha256,r.size FROM visible_members m
           LEFT JOIN revisions r USING(rev) WHERE m.g=?""", (generation,))}
    sizes = {row[0]: row[1] for row in db.execute(
        "SELECT path, size FROM visible_dependencies WHERE g=?", (generation,))}
    hashes = {row[0]: row[1] for row in db.execute(
        "SELECT path, sha256 FROM visible_dependencies WHERE g=? AND status='hashed'", (generation,))}
    roots = project_roots_at(db, generation)

    def within(path):
        return project is None or "/" not in path or path_in_project(path, project, roots)

    if any(row["status"] in ("failed", "unstable") and within(path) for path, row in members.items()):
        return {"level": "unknown", "incomplete": True, "reason": "unreadable_member"}

    changed, seen, rehashed = [], set(), 0
    deadline = time.monotonic() + seconds
    try:
        with ws.source() as source:
            for count, (path, st, reason) in enumerate(source.walk()):
                if count >= max_entries:
                    return {"level": "unknown", "incomplete": True, "reason": "entry_budget_exceeded",
                            "max_entries": max_entries}
                if time.monotonic() > deadline:
                    return {"level": "unknown", "incomplete": True, "reason": "time_budget_exceeded",
                            "seconds": seconds}
                if reason == "unreadable-subtree":
                    return {"level": "unknown", "incomplete": True, "reason": "unreadable_source",
                            "path": path}
                if reason == "unsafe-name":
                    continue
                seen.add(path)
                held = members.get(path)
                if not within(path) or reason:
                    if reason and held and held["status"] == "indexed" and within(path):
                        changed.append(path)
                    continue
                if not held:
                    changed.append(path)
                elif ((held["device"], held["inode"], held["mtime_ns"]) != (st.st_dev, st.st_ino, st.st_mtime_ns)
                      or held["ctime_ns"] not in (None, st.st_ctime_ns)
                      or (held["size"] if held["size"] is not None else sizes.get(path, st.st_size)) != st.st_size):
                    expected = held["sha256"] or hashes.get(path)
                    rehashed += 1
                    if rehashed > max_rehashes:
                        return {"level": "unknown", "incomplete": True, "reason": "rehash_budget_exceeded",
                                "max_rehashes": max_rehashes}
                    if not expected or source.read(path, capture=False)[1] != expected:
                        changed.append(path)
    except (Error, OSError):
        return {"level": "unknown", "incomplete": True, "reason": "unreadable_source"}
    changed.extend(path for path, row in members.items()
                   if path not in seen and row["status"] in ("indexed", "unsupported") and within(path))
    if changed:
        return {"level": "changed_since_scan", "changed": len(changed), "paths": sorted(changed)[:3]}
    return {"level": "metadata_checked"}


def check_governing_claims(db, governing_revs, *, max_chunks=50, claim_re=None, numbers=None):
    """Scan governing chunks for numeric claim contradictions within a chunk budget (R07).

    If any governing revision has more than max_chunks chunks and no contradiction was found
    within the examined prefix, returns status='unknown', truncated=True, incomplete=True
    so complete validation is invalidated rather than falsely passing.
    """
    if claim_re is None or numbers is None:
        from .context import CLAIM, NUMBERS
        claim_re = claim_re or CLAIM
        numbers = numbers or NUMBERS

    claims = {}
    truncated_revs = []
    examined = 0
    for rev in governing_revs:
        if max_chunks is None:
            rows = db.execute("SELECT body FROM chunks WHERE rev=? ORDER BY sequence", (rev,)).fetchall()
        else:
            rows = db.execute(
                "SELECT body FROM chunks WHERE rev=? ORDER BY sequence LIMIT ?",
                (rev, max_chunks + 1),
            ).fetchall()
            if len(rows) > max_chunks:
                truncated_revs.append(rev)
                rows = rows[:max_chunks]
        for chunk in rows:
            examined += 1
            for match in claim_re.finditer(chunk["body"]):
                source, value, unit = (part.lower().strip() for part in match.groups())
                value = int(value) if value.isdecimal() else numbers[value]
                claims.setdefault((source, unit), set()).add(value)
    if any(len(values) > 1 for values in claims.values()):
        return {"status": "conflicted", "disputed": True, "truncated": bool(truncated_revs),
                "incomplete": bool(truncated_revs), "complete_validation": False,
                "truncated_revisions": truncated_revs, "examined_chunks": examined}
    if truncated_revs:
        return {"status": "unknown", "disputed": False, "truncated": True,
                "incomplete": True, "complete_validation": False,
                "reason": "governing_claim_check_truncated",
                "truncated_revisions": truncated_revs, "examined_chunks": examined}
    return {"status": "clear", "disputed": False, "truncated": False,
            "incomplete": False, "complete_validation": True,
            "truncated_revisions": [], "examined_chunks": examined}


def validate_completeness(db, ws, generation, *, row=None, latest=None, project=None,
                          governing_revs=None, max_entries=20000, seconds=1.0,
                          max_rehashes=200, max_chunks=50):
    """Unified completeness & freshness check for R07 across handoff, inventory, and governing chunks."""
    reasons = []
    hf = None
    if row is not None:
        hf = handoff_freshness(db, ws, row, generation, latest if latest is not None else generation)
        if hf["status"] == "changed":
            reasons.append("handoff_references_changed")
        elif hf["status"] == "unverified_intent":
            reasons.append("unverified_intent")

    inv = inventory(db, ws, generation, project=project, max_entries=max_entries,
                    seconds=seconds, max_rehashes=max_rehashes)
    if inv["level"] == "changed_since_scan":
        reasons.append("inventory_changed_since_scan")
    elif inv["level"] == "unknown" or inv.get("incomplete"):
        reasons.append(inv.get("reason") or "inventory_incomplete")

    gc = None
    if governing_revs:
        gc = check_governing_claims(db, governing_revs, max_chunks=max_chunks)
        if gc["status"] == "conflicted":
            reasons.append("governing_evidence_disagrees")
        elif gc["status"] == "unknown" or gc.get("truncated"):
            reasons.append("governing_claim_check_truncated")

    if any(r in ("handoff_references_changed", "inventory_changed_since_scan") for r in reasons):
        status = "changed"
    elif "governing_evidence_disagrees" in reasons:
        status = "conflicted"
    elif reasons:
        status = "unknown"
    else:
        status = "verified"

    return {
        "complete": not reasons,
        "status": status,
        "incomplete": bool(inv.get("incomplete") or (gc and gc.get("incomplete"))),
        "reasons": reasons,
        "inventory": inv,
        "handoff_freshness": hf,
        "governing_claims": gc,
    }
