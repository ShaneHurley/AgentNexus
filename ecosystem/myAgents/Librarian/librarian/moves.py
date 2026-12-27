"""Operator-side move engine. The distributed CLI and MCP have no authorizer."""
from dataclasses import dataclass
import ctypes
import errno
import json
import os
from pathlib import Path
import stat
import time
from typing import Callable

from .access import identity
from .common import Error, fingerprint, packed, require, uid, utc
from .config import INBOX, comparison, relative
from .scan import scan
from .search import reindex
from .store import current, transaction


@dataclass(frozen=True)
class Approval:
    operator: str
    binding: tuple[int, int]
    workspace: str
    policy_hash: str
    plan_hash: str
    generation: int
    count: int
    expiry: float
    direction: str


class ExclusiveRename:
    """Native exclusive rename and a same-directory collision probe."""

    def __init__(self, library: Path):
        self.library = ctypes.CDLL(str(library), use_errno=True)
        self.rename = self.library.librarian_rename_exclusive
        self.rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p]
        self.rename.restype = ctypes.c_int

    def __call__(self, from_fd, from_name, to_fd, to_name):
        if self.rename(from_fd, os.fsencode(from_name), to_fd, os.fsencode(to_name)):
            number = ctypes.get_errno()
            raise OSError(number, os.strerror(number))

    def probe(self, staging):
        """Run in private staging on the same volume before using the engine."""
        fd = os.open(staging, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
        name, target = "probe-" + uid(), "probe-" + uid()
        created = []
        try:
            for entry in (name, target):
                handle = os.open(entry, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
                created.append(entry)
                os.close(handle)
            try:
                self(fd, name, fd, target)
            except OSError as error:
                require(error.errno == errno.EEXIST, "UNAVAILABLE", "Exclusive rename is unavailable")
            else:
                raise Error("UNAVAILABLE", "Native rename replaced an occupied path")
            os.unlink(target, dir_fd=fd)
            created.remove(target)
            self(fd, name, fd, target)
            created[:] = [target]
            return os.fstat(fd).st_dev
        finally:
            for entry in created:
                try:
                    os.unlink(entry, dir_fd=fd)
                except FileNotFoundError:
                    pass
            os.close(fd)


def plan_record(db, ws, identifier):
    row = db.execute("SELECT * FROM plans WHERE id=?", (identifier,)).fetchone()
    require(row, "NOT_FOUND", "Plan is unknown")
    body = json.loads(row["body"])
    require(body["workspace_id"] == ws.name and body["policy_hash"] == ws.policy_hash
            and fingerprint(body) == row["sha256"], "STALE", "Plan or workspace binding changed")
    return row, body


def event(db, identifier, name):
    db.execute("INSERT INTO events(plan,created,code) VALUES(?,?,?)", (identifier, utc(), name))


def approve_request(ws, row, body, approve: Callable, direction, generation, count):
    report = {"plan_hash": row["sha256"], "workspace": ws.name, "binding": ws.binding,
              "policy_hash": ws.policy_hash, "generation": generation, "count": count,
              "direction": direction, "moves": body["moves"], "expiry": body["expiry"]}
    result = approve(report)
    require(isinstance(result, Approval) and bool(result.operator), "DENIED", "Operator approval is required")
    require((result.binding, result.workspace, result.policy_hash, result.plan_hash, result.generation,
             result.count, result.direction) ==
            (ws.binding, ws.name, ws.policy_hash, row["sha256"], generation, count, direction)
            and time.time() < result.expiry and result.expiry <= time.time() + 1800,
            "DENIED", "Approval binding or deadline is invalid")
    if direction == "apply":
        require(time.time() < body["expiry"] and result.expiry <= body["expiry"],
                "DENIED", "Preview expired")
    return result


def check_path(path):
    relative(path)
    require(path.startswith(INBOX + "/") and Path(path).suffix.lower() in (".md", ".txt"),
            "DENIED", "Plan path is outside the configured inbox")


def observed(source, path, parent_identity, item):
    check_path(path)
    try:
        with source.parent(path) as (fd, name):
            if identity(os.fstat(fd)) != tuple(parent_identity):
                return "different"
            equivalents = [entry for entry in os.listdir(fd) if comparison(entry) == comparison(name)]
            if not equivalents:
                return "absent"
            if equivalents != [name]:
                return "different"
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                return "different"
            st, sha, _ = source._read(fd, name, False, 100 * 1024**2)
            if list(identity(st)) == [item["device"], item["inode"]] and sha == item["sha256"]:
                return "matches"
    except (Error, OSError):
        return "different"
    return "different"


def pair(source, item):
    return (observed(source, item["src"], item["source_parent"], item),
            observed(source, item["dst"], item["destination_parent"], item))


def reversed_item(item):
    return dict(item, src=item["dst"], dst=item["src"],
                source_parent=item["destination_parent"], destination_parent=item["source_parent"])


def fsync_directory(fd):
    try:
        os.fsync(fd)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise


def persist_result(db, identifier, seq, state, observations):
    db.execute("UPDATE operations SET state=?,observed=? WHERE plan=? AND seq=?",
               (state, packed(observations), identifier, seq))
    event(db, identifier, state)


def final_publish(ws, db, identifier, body, direction, crash):
    states = {row["seq"]: row["state"] for row in db.execute(
        "SELECT seq,state FROM operations WHERE plan=?", (identifier,))}
    if direction == "apply":
        mapping = {item["dst"]: item["src"] for seq, item in enumerate(body["moves"])
                   if states[seq] == "applied"}
        end = "committed" if len(mapping) == len(states) else "reconciled_partial"
    else:
        mapping = {item["src"]: item["dst"] for seq, item in enumerate(body["moves"])
                   if states[seq] == "rolled_back"}
        end = "rolled_back" if not any(state == "applied" for state in states.values()) else "rollback_pending"

    def complete(catalog, result):
        reindex(catalog)
        catalog.execute("UPDATE plans SET state=? WHERE id=?", (end, identifier))
        event(catalog, identifier, end)
        if end == "rollback_pending":
            catalog.execute("UPDATE workspace SET dirty=1")

    crash("before-catalog-publication", -1)
    result = scan(ws, full=True, writer=False, finish_job=complete, move_map=mapping,
                  allow_pending=True)
    return {"plan_id": identifier, "state": end, "counts": result["counts"],
            "generation": result["generation"], "operations": states}


def execute(ws, identifier, native, authorizer, direction="apply", crash=lambda *_: None):
    """Call only in a separate trusted operator process with an independent authorizer."""
    require(direction in {"apply", "rollback"}, "INVALID", "Unknown move direction")
    assert_filing_disabled(ws)
    require(authorizer is not None, "DENIED", "Independent local approval is unavailable")
    with ws.writer(), ws.database() as db, ws.source() as source:
        require(native.probe(ws.directory / "staging") == ws.binding[0], "UNAVAILABLE",
                "Native probe must run on the source volume")
        row, body = plan_record(db, ws, identifier)
        generation = current(db)
        require(not db.execute("""SELECT 1 FROM plans WHERE id!=? AND state IN
          ('applying','needs_recovery','rolling_back','rollback_pending','rollback_conflict')""",
                               (identifier,)).fetchone(), "CONFLICT", "Another plan needs recovery")
        if direction == "apply":
            require(row["state"] == "draft" and generation == body["generation"], "STALE", "Preview is no longer current")
            items = list(enumerate(body["moves"]))
        else:
            require(row["state"] in ("committed", "reconciled_partial", "rollback_pending"), "CONFLICT",
                    "Only reconciled applied items can be rolled back")
            applied = {op[0] for op in db.execute("SELECT seq FROM operations WHERE plan=? AND state='applied'",
                                                   (identifier,))}
            items = [(i, reversed_item(item)) for i, item in reversed(list(enumerate(body["moves"]))) if i in applied]
        require(items and len(items) <= 25, "INVALID", "Plan has no eligible operations")
        approval = approve_request(ws, row, body, authorizer, direction, generation, len(items))
        for _, item in items:
            require(pair(source, item) == ("matches", "absent"), "CONFLICT",
                    "Source identity, bytes, parents or destination changed")
        with transaction(db, write=True):
            db.execute("UPDATE plans SET state=? WHERE id=?",
                       ("applying" if direction == "apply" else "rolling_back", identifier))
            event(db, identifier, direction + "-authorized")
            db.execute("UPDATE workspace SET dirty=1")
        begin, end = ("apply-intent", "applied") if direction == "apply" else ("rollback-intent", "rolled_back")
        for seq, item in items:
            crash("before-intent", seq)
            require(time.time() < approval.expiry and pair(source, item) == ("matches", "absent"),
                    "CONFLICT", "Plan changed before an operation. Recover the journal.")
            with transaction(db, write=True):
                persist_result(db, identifier, seq, begin, ("matches", "absent"))
            crash("after-intent", seq)
            try:
                with source.parent(item["src"]) as (a, old), source.parent(item["dst"]) as (b, new):
                    require(list(identity(os.fstat(a))) == item["source_parent"]
                            and list(identity(os.fstat(b))) == item["destination_parent"],
                            "CONFLICT", "Parent binding changed")
                    st, sha, _ = source._read(a, old, False, 100 * 1024**2)
                    require(list(identity(st)) == [item["device"], item["inode"]] and sha == item["sha256"],
                            "CONFLICT", "Source changed before native rename")
                    native(a, old, b, new)
                    crash("after-rename", seq)
                    fsync_directory(a)
                    if identity(os.fstat(a)) != identity(os.fstat(b)):
                        fsync_directory(b)
                after = pair(source, item)
                require(after == ("absent", "matches"), "CONFLICT", "Move verification failed")
                crash("after-verification", seq)
                with transaction(db, write=True):
                    persist_result(db, identifier, seq, end, after)
                crash("after-journal-commit", seq)
            except (Error, OSError):
                with transaction(db, write=True):
                    db.execute("UPDATE plans SET state=? WHERE id=?", (
                        "needs_recovery" if direction == "apply" else "rollback_conflict", identifier))
                    event(db, identifier, "verification-or-rename-failed")
                raise
        return final_publish(ws, db, identifier, body, direction, crash)


def assert_filing_disabled(ws):
    """Enforce that physical filing stays disabled in this release (A03)."""
    require(bool(ws.policy.get("moves", False)), "DENIED", "Physical filing is disabled in this release")


def physical_action(ws, action: str, *args, **kwargs):
    """Reject approve/apply/rollback/recover physical filing operations when moves=False."""
    require(action in {"approve", "apply", "rollback", "recover"}, "INVALID", "Unknown filing action")
    assert_filing_disabled(ws)


def _tree_digests(root: Path) -> dict:
    """Streamed SHA-256 of every regular file under root (never loads a file into memory)."""
    import hashlib
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        h = hashlib.sha256()
        with open(p, "rb") as handle:
            while block := handle.read(1024 ** 2):
                h.update(block)
        out[p.relative_to(root).as_posix()] = h.hexdigest()
    return out


def simulate_relocation_on_clone(ws, scope: str = INBOX) -> dict:
    """Preview and dry-run relocation + inverse undo on a disposable clone without modifying originals (A03)."""
    import shutil
    from tempfile import TemporaryDirectory

    from .config import policy_for
    from .plans import analyze_references, organize
    from .store import init, Workspace

    require(not ws.policy.get("moves", False), "DENIED", "Physical filing must stay disabled")
    preview = organize(ws, scope)
    with TemporaryDirectory(dir="/private/tmp" if Path("/private/tmp").is_dir() else None,
                            prefix="nl-a03-clone-") as tmp:
        base = Path(tmp).resolve()
        clone_root = base / "clone_root"
        clone_home = base / "clone_home"
        shutil.copytree(ws.path, clone_root, symlinks=True)
        prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(clone_home)
        try:
            init(clone_root, "clonews", policy_for(
                filing_rules=ws.policy.get("filing_rules", {}),
                exclude_prefixes=list(ws.policy.get("exclude_prefixes", []))))
            clone_ws = Workspace("clonews")
            scan(clone_ws, full=True)
            before_files = _tree_digests(clone_root)
            applied = []
            for item in preview["moves"]:
                src_file = clone_root / item["src"]
                dst_file = clone_root / item["dst"]
                require(src_file.is_file() and not src_file.is_symlink(), "CONFLICT", "Clone source is not a regular file")
                require(not dst_file.exists() and not dst_file.is_symlink(), "CONFLICT", "Clone destination occupied")
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                require(not any(parent.is_symlink() for parent in (dst_file.parent, *dst_file.parent.parents)
                                if clone_root in parent.parents or parent == clone_root),
                        "DENIED", "Clone destination path crosses a symlink")
                # Exclusive link+unlink never overwrites a destination that appeared meanwhile.
                os.link(src_file, dst_file)
                os.unlink(src_file)
                applied.append(item)

            scan(clone_ws, full=True)
            with clone_ws.database() as db, clone_ws.source() as src:
                post_analysis = analyze_references(db, current(db), src)
                broken_links = [
                    u for u in post_analysis["unknown_external_references"]
                ]
                for src_path, targets in post_analysis["outbound"].items():
                    for t in targets:
                        if not (clone_root / t["resolved"]).exists() and not (
                            not Path(t["resolved"]).suffix and (clone_root / (t["resolved"] + ".md")).exists()
                        ):
                            broken_links.append({"source": src_path, "target": t["raw"], "reason": "broken-relative-link"})

            # Execute inverse operations on the clone and verify exact round-trip restoration.
            for item in reversed(applied):
                inv = item["inverse"]
                os.replace(clone_root / inv["src"], clone_root / inv["dst"])

            after_undo = _tree_digests(clone_root)
            return {
                "simulated_on_clone": True,
                "originals_untouched": True,
                "execution_enabled": False,
                "applied_count": len(applied),
                "blocked_count": len(preview["blocked"]),
                "broken_links": broken_links,
                "inverse_verified": after_undo == before_files,
                "moves": applied,
                "blocked": preview["blocked"],
            }
        finally:
            if prev_home is None:
                os.environ.pop("LIBRARIAN_HOME", None)
            else:
                os.environ["LIBRARIAN_HOME"] = prev_home
