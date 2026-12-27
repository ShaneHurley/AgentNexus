"""Single-authority SQLite Restriction Ledger and digest-bound approvals (Draft 2 D15).

Never participates in cross-DB WAL ATTACH writes. Every revocation, forget marker,
and approval commits here first inside an explicit BEGIN IMMEDIATE transaction with
autocommit=True, synchronous=FULL, fullfsync=ON, and busy_timeout=5000.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sqlite3

from .common import Error, digest, require, uid, utc

LEDGER_FORMAT = 1


def _parse_utc(ts: str) -> datetime:
    require(isinstance(ts, str) and bool(ts.strip()), "INVALID", "UTC timestamp is required")
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise Error("INVALID", f"Invalid ISO-8601 timestamp: {ts!r}") from exc
    require(dt.tzinfo is not None, "INVALID", "Timestamp must include timezone offset or 'Z'")
    return dt.astimezone(timezone.utc)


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


class RestrictionLedger:
    """Owner-level monotonic restriction epoch, denial tombstones, and one-use approvals."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._init_schema()

    def _init_schema(self) -> None:
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )"""
                )
                row = conn.execute("SELECT value FROM meta WHERE key='format'").fetchone()
                if row is None:
                    conn.execute("INSERT INTO meta VALUES('format', ?)", (str(LEDGER_FORMAT),))
                    conn.execute("INSERT INTO meta VALUES('policy_epoch', '1')")
                    conn.execute("INSERT INTO meta VALUES('restriction_seq', '0')")
                    conn.execute("INSERT INTO meta VALUES('open_session', '0')")
                    conn.execute("INSERT INTO meta VALUES('installation', ?)", (uid(),))
                else:
                    require(int(row["value"]) == LEDGER_FORMAT, "UNAVAILABLE",
                            f"Unsupported ledger format: {row['value']}")
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS restriction (
                        seq INTEGER PRIMARY KEY,
                        event_id TEXT UNIQUE NOT NULL,
                        kind TEXT NOT NULL,
                        opaque_target TEXT NOT NULL,
                        scope TEXT NOT NULL,
                        issued_at TEXT NOT NULL
                    )"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS output_approvals (
                        approval_id TEXT PRIMARY KEY,
                        subject TEXT NOT NULL,
                        action TEXT NOT NULL,
                        destination TEXT NOT NULL,
                        selection_digest TEXT NOT NULL,
                        output_digest TEXT NOT NULL,
                        policy_epoch INTEGER NOT NULL,
                        restriction_seq INTEGER NOT NULL,
                        expires_at TEXT NOT NULL,
                        state TEXT NOT NULL
                    )"""
                )
        finally:
            conn.close()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def head(self) -> dict:
        conn = _connect(self.path)
        try:
            with _read_tx(conn):
                epoch = int(conn.execute("SELECT value FROM meta WHERE key='policy_epoch'").fetchone()["value"])
                seq = int(conn.execute("SELECT value FROM meta WHERE key='restriction_seq'").fetchone()["value"])
                open_sess = conn.execute("SELECT value FROM meta WHERE key='open_session'").fetchone()["value"] == "1"
                install = conn.execute("SELECT value FROM meta WHERE key='installation'").fetchone()["value"]
                rows = conn.execute(
                    "SELECT seq, event_id, kind, opaque_target, scope, issued_at FROM restriction ORDER BY seq"
                ).fetchall()
                h = hashlib.sha256()
                for r in rows:
                    h.update(f"{r['seq']}|{r['event_id']}|{r['kind']}|{r['opaque_target']}|{r['scope']}|{r['issued_at']}\n".encode("utf-8"))
                return {
                    "authority_id": f"local:{install}",
                    "installation": install,
                    "policy_epoch": epoch,
                    "restriction_seq": seq,
                    "ledger_sha256": h.hexdigest(),
                    "updated_utc": utc(),
                    "open_session": open_sess,
                }
        finally:
            conn.close()

    def record_restriction(self, kind: str, opaque_target: str, scope: str = "global") -> dict:
        """Append a denial/forget/revoke event and advance policy_epoch atomically."""
        require(kind in ("revoke", "forget", "withdraw", "expire"), "INVALID", f"Invalid restriction kind: {kind}")
        require(bool(opaque_target and opaque_target.strip()), "INVALID", "opaque_target is required")
        event_id = uid()
        now = utc()
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                seq = int(conn.execute("SELECT value FROM meta WHERE key='restriction_seq'").fetchone()["value"]) + 1
                epoch = int(conn.execute("SELECT value FROM meta WHERE key='policy_epoch'").fetchone()["value"]) + 1
                conn.execute(
                    "INSERT INTO restriction(seq, event_id, kind, opaque_target, scope, issued_at) VALUES(?,?,?,?,?,?)",
                    (seq, event_id, kind, opaque_target, scope, now),
                )
                conn.execute("UPDATE meta SET value=? WHERE key='restriction_seq'", (str(seq),))
                conn.execute("UPDATE meta SET value=? WHERE key='policy_epoch'", (str(epoch),))
            return {"seq": seq, "event_id": event_id, "policy_epoch": epoch, "kind": kind,
                    "opaque_target": opaque_target, "scope": scope, "issued_at": now}
        finally:
            conn.close()

    def is_restricted(self, opaque_target: str) -> bool:
        conn = _connect(self.path)
        try:
            with _read_tx(conn):
                row = conn.execute(
                    "SELECT 1 FROM restriction WHERE opaque_target=? LIMIT 1", (opaque_target,)
                ).fetchone()
                return row is not None
        finally:
            conn.close()

    def create_approval(self, *, subject: str, action: str, destination: str,
                        selection_digest: str, output_digest: str, expires_at: str) -> dict:
        _parse_utc(expires_at)
        approval_id = uid()
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                epoch = int(conn.execute("SELECT value FROM meta WHERE key='policy_epoch'").fetchone()["value"])
                seq = int(conn.execute("SELECT value FROM meta WHERE key='restriction_seq'").fetchone()["value"])
                conn.execute(
                    """INSERT INTO output_approvals VALUES(?,?,?,?,?,?,?,?,?, 'pending')""",
                    (approval_id, subject, action, destination, selection_digest, output_digest,
                     epoch, seq, expires_at),
                )
            return {
                "approval_id": approval_id, "policy_epoch": epoch, "restriction_seq": seq,
                "output_digest": output_digest, "expires_at": expires_at, "state": "pending",
            }
        finally:
            conn.close()

    def consume_approval(
        self,
        approval_id: str,
        *,
        expected_output_digest: str,
        expected_destination: str | None = None,
        expected_action: str | None = None,
        expected_subject: str | None = None,
        expected_selection_digest: str | None = None,
    ) -> dict:
        """One-use approval consumption serialized with policy_epoch, restriction_seq,
        expiry, destination, action, subject, selection_digest, and output_digest."""
        now_dt = datetime.now(timezone.utc)
        conn = _connect(self.path)
        try:
            with _write_tx(conn):
                epoch = int(conn.execute("SELECT value FROM meta WHERE key='policy_epoch'").fetchone()["value"])
                seq = int(conn.execute("SELECT value FROM meta WHERE key='restriction_seq'").fetchone()["value"])
                row = conn.execute(
                    "SELECT * FROM output_approvals WHERE approval_id=?", (approval_id,)
                ).fetchone()
                require(row is not None, "NOT_FOUND", "Unknown approval")
                require(row["state"] == "pending", "CONFLICT", "Approval already consumed or expired")
                require(row["policy_epoch"] == epoch and row["restriction_seq"] == seq,
                        "STALE", "Authority changed since approval")
                require(_parse_utc(row["expires_at"]) > now_dt, "STALE", "Approval expired")
                if expected_subject is not None:
                    require(row["subject"] == expected_subject, "STALE", "Approval subject mismatch")
                if expected_action is not None:
                    require(row["action"] == expected_action, "STALE", "Approval action mismatch")
                if expected_destination is not None:
                    require(row["destination"] == expected_destination, "STALE",
                            "Approval destination differs from target")
                if expected_selection_digest is not None:
                    require(row["selection_digest"] == expected_selection_digest, "STALE",
                            "Selection digest differs from approved inventory")
                require(row["output_digest"] == expected_output_digest,
                        "STALE", "Output digest differs from approved bytes")
                cur = conn.execute(
                    "UPDATE output_approvals SET state='consumed' WHERE approval_id=? AND state='pending'",
                    (approval_id,),
                )
                require(cur.rowcount == 1, "CONFLICT", "Concurrent approval consumption")
            return {"approval_id": approval_id, "state": "consumed", "policy_epoch": epoch, "restriction_seq": seq}
        finally:
            conn.close()


def read_head_if_exists(path: Path, *, fallback_installation: str = "uninitialized") -> dict:
    """Read a RestrictionLedger head WITHOUT creating or modifying any files on disk."""
    db_path = Path(path)
    if not db_path.is_file():
        return {
            "authority_id": f"local:{fallback_installation}",
            "installation": fallback_installation,
            "policy_epoch": 0,
            "restriction_seq": 0,
            "ledger_sha256": hashlib.sha256(b"").hexdigest(),
            "updated_utc": utc(),
            "open_session": False,
        }
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, autocommit=True, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        with _read_tx(conn):
            fmt = int(conn.execute("SELECT value FROM meta WHERE key='format'").fetchone()["value"])
            require(fmt == LEDGER_FORMAT, "UNAVAILABLE", f"Unsupported ledger format: {fmt}")
            epoch = int(conn.execute("SELECT value FROM meta WHERE key='policy_epoch'").fetchone()["value"])
            seq = int(conn.execute("SELECT value FROM meta WHERE key='restriction_seq'").fetchone()["value"])
            open_sess = conn.execute("SELECT value FROM meta WHERE key='open_session'").fetchone()["value"] == "1"
            install = conn.execute("SELECT value FROM meta WHERE key='installation'").fetchone()["value"]
            rows = conn.execute(
                "SELECT seq, event_id, kind, opaque_target, scope, issued_at FROM restriction ORDER BY seq"
            ).fetchall()
            h = hashlib.sha256()
            for r in rows:
                h.update(f"{r['seq']}|{r['event_id']}|{r['kind']}|{r['opaque_target']}|{r['scope']}|{r['issued_at']}\n".encode("utf-8"))
            return {
                "authority_id": f"local:{install}",
                "installation": install,
                "policy_epoch": epoch,
                "restriction_seq": seq,
                "ledger_sha256": h.hexdigest(),
                "updated_utc": utc(),
                "open_session": open_sess,
            }
    finally:
        conn.close()


def workspace_ledger_head_readonly(ws) -> dict:
    """Return the workspace RestrictionLedger head without creating restrictions.sqlite."""
    return read_head_if_exists(
        Path(ws.directory) / "restrictions.sqlite",
        fallback_installation=str(ws.name),
    )


def workspace_ledger(ws) -> RestrictionLedger:
    """Return the owner-level RestrictionLedger stored alongside workspace state."""
    return RestrictionLedger(Path(ws.directory) / "restrictions.sqlite")


def export_witness(ledger_head: dict) -> dict:
    """Build a canonical D04 freshness witness record from a RestrictionLedger head."""
    from .contracts import RestrictionHeadV1, canonical_json
    rec = RestrictionHeadV1(
        authority_id=str(ledger_head["authority_id"]),
        installation=str(ledger_head["installation"]),
        restriction_seq=int(ledger_head["restriction_seq"]),
        ledger_sha256=str(ledger_head["ledger_sha256"]),
        updated_utc=str(ledger_head["updated_utc"]),
        open_session=bool(ledger_head.get("open_session", False)),
    )
    payload = rec.to_dict()
    witness_digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return {**payload, "witness_digest": witness_digest}


def verify_freshness_witness(local_head: dict, witness: dict | None) -> dict:
    """Verify a local ledger head against an independent D04 freshness witness.

    Never throws on missing or stale witness; returns a structured verdict so
    restore can fail closed (strip grants, enable read-only break-glass mode).
    """
    from .contracts import RestrictionHeadV1, canonical_json
    if not isinstance(witness, dict):
        return {"verified": False, "reason": "missing_witness"}
    expected_digest = witness.get("witness_digest")
    if not isinstance(expected_digest, str) or len(expected_digest) != 64:
        return {"verified": False, "reason": "invalid_witness_digest"}
    body = {k: v for k, v in witness.items() if k != "witness_digest"}
    try:
        RestrictionHeadV1.from_dict(body)
        computed = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        return {"verified": False, "reason": "malformed_witness"}
    if computed != expected_digest:
        return {"verified": False, "reason": "witness_tampered"}
    if local_head.get("installation") != body["installation"]:
        return {"verified": False, "reason": "installation_mismatch"}
    local_seq = int(local_head.get("restriction_seq", -1))
    witness_seq = int(body["restriction_seq"])
    if local_seq < witness_seq:
        return {"verified": False, "reason": "backup_behind_witness",
                "local_seq": local_seq, "witness_seq": witness_seq}
    if local_seq == witness_seq and local_head.get("ledger_sha256") != body["ledger_sha256"]:
        return {"verified": False, "reason": "ledger_hash_mismatch"}
    return {"verified": True, "reason": "fresh", "local_seq": local_seq, "witness_seq": witness_seq}
