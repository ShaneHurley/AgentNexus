"""Owner methods registry (Draft 2 D09, D15).

Stores approved generalized methods, exact normalized alias postings, private origins,
named destination collection grants, and destination-local use outcomes.
Uses Python 3.12 autocommit=True with explicit BEGIN IMMEDIATE, synchronous=FULL,
fullfsync=ON, and busy_timeout=5000. Never mounted into a worker.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
import unicodedata

from .common import Error, digest, require, uid, utc

METHODS_FORMAT = 1
MAX_ALIAS_LEN = 96
MAX_ALIASES = 12
MAX_PROPOSALS = 3


def _parse_utc(ts: str) -> datetime:
    require(isinstance(ts, str) and bool(ts.strip()), "INVALID", "UTC expiry timestamp is required")
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise Error("INVALID", f"Invalid ISO-8601 expiry timestamp: {ts!r}") from exc
    require(dt.tzinfo is not None, "INVALID", "Expiry timestamp must include timezone offset or 'Z'")
    return dt.astimezone(timezone.utc)


def normalize_alias(value: str) -> str:
    key = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    require(bool(re.fullmatch(r"[\w.+/# -]{1,96}", key)), "INVALID",
            "Alias must be 1 to 96 safe characters")
    return key


def _connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    conn = sqlite3.connect(str(path), autocommit=True, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA fullfsync=ON")
    conn.execute("PRAGMA checkpoint_fullfsync=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def _write_tx(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


@contextmanager
def _read_tx(conn: sqlite3.Connection):
    conn.execute("BEGIN DEFERRED")
    try:
        yield
    finally:
        if conn.in_transaction:
            conn.execute("COMMIT")


class MethodStore:
    """Private owner database for reviewed reusable methods and collection grants."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._init_schema()

    def _init_schema(self) -> None:
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"""
                )
                row = conn.execute("SELECT value FROM meta WHERE key='format'").fetchone()
                if row is None:
                    conn.execute("INSERT INTO meta VALUES('format', ?)", (str(METHODS_FORMAT),))
                else:
                    require(int(row["value"]) == METHODS_FORMAT, "UNAVAILABLE",
                            f"Unsupported methods DB format: {row['value']}")
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS method_version (
                        id TEXT NOT NULL,
                        version INTEGER NOT NULL,
                        body TEXT NOT NULL,
                        counterexample TEXT NOT NULL,
                        test_hint TEXT NOT NULL,
                        state TEXT NOT NULL,
                        digest TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY(id, version)
                    )"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS private_origin (
                        id TEXT NOT NULL,
                        version INTEGER NOT NULL,
                        workspace_uid TEXT NOT NULL,
                        project_id TEXT NOT NULL,
                        span_id TEXT NOT NULL,
                        approval_id TEXT NOT NULL,
                        PRIMARY KEY(id, version),
                        FOREIGN KEY(id, version) REFERENCES method_version(id, version) ON DELETE CASCADE
                    )"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS alias_posting (
                        collection TEXT NOT NULL,
                        term TEXT NOT NULL,
                        id TEXT NOT NULL,
                        version INTEGER NOT NULL,
                        PRIMARY KEY(collection, term, id, version),
                        FOREIGN KEY(id, version) REFERENCES method_version(id, version) ON DELETE CASCADE
                    ) WITHOUT ROWID"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS collection_grant (
                        grant_id TEXT PRIMARY KEY,
                        subject TEXT NOT NULL,
                        destination TEXT NOT NULL,
                        collection TEXT NOT NULL,
                        purpose TEXT NOT NULL,
                        epoch INTEGER NOT NULL,
                        generation INTEGER NOT NULL,
                        expiry TEXT NOT NULL,
                        revoked INTEGER NOT NULL DEFAULT 0
                    )"""
                )
                conn.execute(
                    """CREATE INDEX IF NOT EXISTS idx_collection_grant_lookup
                       ON collection_grant(subject, destination, purpose, collection)"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS use_outcome (
                        outcome_id TEXT PRIMARY KEY,
                        project TEXT NOT NULL,
                        method_id TEXT NOT NULL,
                        version INTEGER NOT NULL,
                        state TEXT NOT NULL,
                        test_ref TEXT NOT NULL,
                        recorded_at TEXT NOT NULL
                    )"""
                )
        finally:
            conn.close()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def add_method(self, *, method_id: str, version: int, body: str, counterexample: str,
                   test_hint: str, collection: str, aliases: list[str],
                   workspace_uid: str, project_id: str, span_id: str, approval_id: str,
                   state: str = "reviewed") -> dict:
        require(state in ("draft", "reviewed", "suspended", "withdrawn", "superseded"),
                "INVALID", f"Invalid method state: {state}")
        norm_aliases = sorted({normalize_alias(a) for a in aliases})
        require(1 <= len(norm_aliases) <= MAX_ALIASES, "INVALID",
                f"Provide 1 to {MAX_ALIASES} unique aliases")
        body_digest = digest(f"{method_id}|{version}|{body}|{counterexample}|{test_hint}".encode("utf-8"))
        now = utc()
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                conn.execute(
                    "INSERT INTO method_version VALUES(?,?,?,?,?,?,?,?)",
                    (method_id, version, body, counterexample, test_hint, state, body_digest, now),
                )
                conn.execute(
                    "INSERT INTO private_origin VALUES(?,?,?,?,?,?)",
                    (method_id, version, workspace_uid, project_id, span_id, approval_id),
                )
                conn.executemany(
                    "INSERT INTO alias_posting VALUES(?,?,?,?)",
                    [(collection, term, method_id, version) for term in norm_aliases],
                )
            return {"id": method_id, "version": version, "digest": body_digest,
                    "collection": collection, "aliases": norm_aliases, "state": state}
        finally:
            conn.close()

    def grant_collection(self, *, subject: str, destination: str, collection: str,
                         purpose: str, epoch: int, generation: int, expiry: str) -> str:
        require(subject != "*" and destination != "*", "INVALID", "Wildcard grants are forbidden")
        _parse_utc(expiry)
        grant_id = uid()
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                conn.execute(
                    "INSERT INTO collection_grant VALUES(?,?,?,?,?,?,?,?,0)",
                    (grant_id, subject, destination, collection, purpose, epoch, generation, expiry),
                )
            return grant_id
        finally:
            conn.close()

    def revoke_collection(self, grant_id: str) -> None:
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                cur = conn.execute("UPDATE collection_grant SET revoked=1 WHERE grant_id=?", (grant_id,))
                require(cur.rowcount == 1, "NOT_FOUND", "Unknown collection grant")
        finally:
            conn.close()

    def lookup(self, *, subject: str, destination: str, purpose: str,
               collection: str, query: str, current_epoch: int) -> list[dict]:
        """Exact normalized alias lookup scoped strictly BEFORE ranking or limiting.
        Never exposes private_origin workspace_uid, project_id, or span_id."""
        term = normalize_alias(query)
        conn = _connect(self.path)
        try:
            with _read_tx(conn):
                grant_rows = conn.execute(
                    """SELECT grant_id, expiry FROM collection_grant
                       WHERE subject=? AND destination=? AND purpose=? AND collection=?
                         AND epoch=? AND revoked=0""",
                    (subject, destination, purpose, collection, current_epoch),
                ).fetchall()
                now_dt = datetime.now(timezone.utc)
                active_grant = None
                for grow in grant_rows:
                    try:
                        if _parse_utc(grow["expiry"]) > now_dt:
                            active_grant = grow
                            break
                    except Error:
                        continue
                if active_grant is None:
                    return []
                rows = conn.execute(
                    """SELECT m.id, m.version, m.body, m.counterexample, m.test_hint, m.digest
                       FROM alias_posting p
                       JOIN method_version m ON m.id=p.id AND m.version=p.version
                       WHERE p.collection=? AND p.term=? AND m.state='reviewed'
                       ORDER BY m.id ASC, m.version ASC""",
                    (collection, term),
                ).fetchall()
                seen_bodies: set[str] = set()
                results: list[dict] = []
                for r in rows:
                    dedup_key = f"{r['body']}|{r['counterexample']}"
                    if dedup_key in seen_bodies:
                        continue
                    seen_bodies.add(dedup_key)
                    results.append({
                        "status": "proposal",
                        "id": r["id"],
                        "version": r["version"],
                        "body": r["body"],
                        "counterexample": r["counterexample"],
                        "test_hint": r["test_hint"],
                        "digest": r["digest"],
                    })
                    if len(results) == MAX_PROPOSALS:
                        break
                return results
        finally:
            conn.close()

    def record_outcome(self, *, project: str, method_id: str, version: int,
                       state: str, test_ref: str) -> str:
        require(state in ("accepted", "adapted", "rejected", "failed"), "INVALID",
                f"Invalid reuse outcome state: {state}")
        outcome_id = uid()
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                conn.execute(
                    "INSERT INTO use_outcome VALUES(?,?,?,?,?,?,?)",
                    (outcome_id, project, method_id, version, state, test_ref, utc()),
                )
            return outcome_id
        finally:
            conn.close()


def workspace_methods(ws) -> MethodStore:
    """Return the private owner MethodStore database stored in workspace state."""
    return MethodStore(Path(ws.directory) / "methods.sqlite")
