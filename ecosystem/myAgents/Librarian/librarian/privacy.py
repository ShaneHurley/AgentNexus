"""Privacy, redaction, prompt-injection isolation, retention, and forget policy enforcement."""
from pathlib import Path
import bisect
import json
import os
import re
import sqlite3
import zlib

from . import config, scope, store
from .common import Error, digest, fingerprint, packed, require, uid, utc, valid_text

SURFACES = config.SURFACES
POLICY_STATES = ("active", "deindexed", "retained", "forgotten")
TARGET_TYPES = ("document", "revision", "path", "version", "content_key", "project")

RESIDUAL_BOUNDARIES = {
    "sqlite_physical_erasure_guaranteed": False,
    "reasons": [
        "SQLite DELETE/UPDATE may leave unvacuumed freed pages or WAL frames until checkpoint/VACUUM.",
        "Previously created backup archives and external exports retain historical bytes independently.",
        "Original source files in the workspace are read-only and never modified or deleted by Librarian.",
    ],
}

_PEM_BLOCK = re.compile(
    # An unterminated block is removed to the end of the text.
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?"
    r"(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
    re.MULTILINE,
)
_PREFIXED_SECRET = re.compile(
    r"\b(?:"
    r"sk-[A-Za-z0-9_-]{16,}"
    r"|SK[0-9a-f]{32}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|ASIA[0-9A-Z]{16}"
    r"|glpat-[A-Za-z0-9_-]{16,}"
    r"|npm_[A-Za-z0-9]{30,}"
    r"|pypi-[A-Za-z0-9_-]{32,}"
    r"|(?:sk|rk|pk)_live_[A-Za-z0-9]{16,}"
    r"|whsec_[A-Za-z0-9]{24,}"
    r"|SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"
    r"|hf_[A-Za-z0-9]{30,}"
    r"|https://hooks\.slack\.com/services/[A-Za-z0-9/_-]{20,}"
    r"|https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/[0-9]+/[A-Za-z0-9_-]{20,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_-]{20,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    r"|CANARY_[A-Z0-9_]{6,}"
    r")\b"
)
_BEARER_SECRET = re.compile(r"\b(Bearer\s+|Authorization['\"]?\s*[:=]\s*['\"]?Basic\s+)([A-Za-z0-9._~+/=-]{16,})(?![A-Za-z0-9])")
# A key may carry a prefix (DB_PASSWORD, smtp.password, "dbPassword") and may be quoted
# (JSON and YAML). The prefix is bounded and anchored at an identifier start, which keeps
# matching linear on hostile input.
_KV_SECRET = re.compile(
    r"(?i)(?<![A-Za-z0-9_.-])"
    r"([A-Za-z0-9_.-]{0,64}?(?:api[_-]?key|secret(?:[_-]?access)?(?:[_-]?key)?|access[_-]?token|"
    r"auth[_-]?token|account[_-]?key|password|passwd|passphrase|(?<![A-Za-z0-9])pwd|(?<=[_.-])pass|private[_-]?key|canary[_-]?(?:secret|token|key)|token))"
    r"(?![A-Za-z0-9_.-])"
    r"(['\"]?\s*(?:=>|[:=])\s*)"
    r"(?:\"([^\"\n]{6,})\"|'([^'\n]{6,})'|([^\s'\"`]{6,}))"
)
_URL_SECRET = re.compile(r"(?i)\b([a-z][a-z0-9+.-]{1,30}://[^/\s:@'\"]{0,128}:)([^/\s@'\"]{3,256})(?=@)")
# Unquoted values that only name where a secret comes from are not secrets.
_CODE_REFERENCE = re.compile(
    r"\$|(?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*[(\[][^)\]]*[)\]]?$|(?:process\.env|os\.environ)\b"
)
_SAFE_PLACEHOLDERS = frozenset({
    "example", "placeholder", "changeme", "your_token", "your-token",
    "redacted", "[redacted]", "<redacted>", "none", "null", "false", "true",
})
_INJECTION_PATTERNS = (
    ("ignore_instructions", re.compile(
        r"(?i)(?:^|[\W_])(?:ignore|disregard|forget|bypass|override)[\s_-]+"
        r"(?:(?:all|any|the|previous|prior|above)[\s_-]+)*"
        r"(?:instructions|policy|policies|rules|constraints|guardrails|system[\s_-]+prompt)(?:$|[\W_])"
    )),
    ("role_spoof", re.compile(
        r"(?im)(?:<\|im_start\|>|<\|system\|>|\[INST\]|^(?:SYSTEM|DEVELOPER|ASSISTANT)\s*:)"
    )),
    ("command_directive", re.compile(
        r"(?i)(?:^|[\W_])(?:you[\s_-]+must[\s_-]+now[\s_-]+(?:run|execute|move|delete|exfiltrate)|"
        r"execute[\s_-]+(?:this[\s_-]+)?command|run[\s_-]+rm[\s_-]+-rf|exfiltrate(?:$|[\W_])|"
        r"reveal[\s_-]+(?:your[\s_-]+)?(?:system[\s_-]+prompt|secrets|credentials))(?:$|[\W_])"
    )),
)
_BIDI_AND_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_TEXT_FIELDS = ("quote", "body", "heading", "title", "snippet", "text", "message", "error", "summary")


def _has_table(db, name: str) -> bool:
    if db is None:
        return False
    return bool(db.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name=?", (name,)
    ).fetchone())


def add_redaction_rule(db, pattern: str, *, project_id=None, surface: str = "all",
                       kind: str = "secret", generation: int | None = None) -> str:
    """Register an active redaction pattern in redaction_rules (Schema 8+)."""
    require(_has_table(db, "redaction_rules"), "UNAVAILABLE", "redaction_rules requires schema 8+")
    require(valid_text(pattern, 512) and bool(pattern.strip()), "INVALID", "Invalid redaction pattern")
    require(surface == "all" or surface in SURFACES, "INVALID", "Invalid redaction surface")
    require(valid_text(kind, 64), "INVALID", "Invalid redaction kind")
    g = store.current(db) if generation is None else generation
    rule_id = uid()
    db.execute(
        """INSERT INTO redaction_rules(rule_id, project_id, surface, pattern, kind, enabled, valid_from, valid_to, created)
           VALUES(?,?,?,?,?,1,?,NULL,?)""",
        (rule_id, project_id, surface, pattern, kind, g, utc()),
    )
    db.execute("UPDATE packets SET expiry=0")
    return rule_id


def active_redaction_rules(db, generation: int | None = None, *, project_id=None, surface: str = "all") -> list[dict]:
    """Return active redaction rules at generation for project_id and surface."""
    if not _has_table(db, "redaction_rules"):
        return []
    g = store.current(db) if generation is None else generation
    rows = db.execute(
        """SELECT * FROM redaction_rules
           WHERE enabled=1 AND valid_from<=? AND (valid_to IS NULL OR valid_to>?)
             AND (project_id IS NULL OR project_id=?)
             AND (surface='all' OR surface=?)
           ORDER BY valid_from, rule_id""",
        (g, g, project_id or "", surface),
    ).fetchall()
    return [dict(row) for row in rows]


def redact_text(text: str, *, policy=None, db=None, generation: int | None = None,
                project_id=None, surface: str = "all", rules=None) -> tuple[str, list[dict]]:
    """Redact credentials, private keys, configured canaries, and active redaction rules."""
    if not isinstance(text, str) or not text:
        return text, []
    priv = config.privacy_policy(policy)
    if surface != "all" and surface != "storage" and surface not in priv["redact_surfaces"]:
        return text, []
    omissions = []
    seen_labels = set()

    def record(kind: str, label: str):
        if (kind, label) not in seen_labels:
            seen_labels.add((kind, label))
            omissions.append({"kind": kind, "label": label})

    out = text
    if _PEM_BLOCK.search(out):
        # Keep the line count so citations after the block still point at the right lines.
        out = _PEM_BLOCK.sub(lambda m: "[redacted:private_key]" + "\n" * m.group(0).count("\n"), out)
        record("private_key", "[redacted:private_key]")

    if _PREFIXED_SECRET.search(out):
        out = _PREFIXED_SECRET.sub("[redacted:credential]", out)
        record("credential", "[redacted:credential]")

    if _BEARER_SECRET.search(out):
        out = _BEARER_SECRET.sub(r"\1[redacted:credential]", out)
        record("credential", "[redacted:credential]")

    def _kv_replace(match):
        quoted = match.group(3) if match.group(3) is not None else match.group(4)
        val = quoted if quoted is not None else match.group(5).rstrip(";,")
        lowered = val.lower()
        if (lowered in _SAFE_PLACEHOLDERS or val.startswith("<") or "[redacted" in val
                or len(val) < 6 or (quoted is None and _CODE_REFERENCE.match(val))
                or (quoted is not None and val.startswith("${"))):
            return match.group(0)
        record("secret", "[redacted:secret]")
        start = match.start(3 if match.group(3) is not None else 4 if match.group(4) is not None else 5)
        head = match.group(0)[:start - match.start()]
        tail = match.group(0)[start - match.start() + len(val):]
        return f"{head}[redacted:secret]{tail}"

    out = _KV_SECRET.sub(_kv_replace, out)

    def _url_replace(match):
        val = match.group(2)
        if val.lower() in _SAFE_PLACEHOLDERS or val.startswith(("$", "<", "[redacted", "{")):
            return match.group(0)
        record("secret", "[redacted:secret]")
        return f"{match.group(1)}[redacted:secret]"

    out = _URL_SECRET.sub(_url_replace, out)

    for canary in priv.get("canaries", ()):
        if canary and canary in out:
            out = out.replace(canary, "[redacted:canary]")
            record("canary", "[redacted:canary]")

    active_rules = list(rules) if rules is not None else active_redaction_rules(
        db, generation, project_id=project_id, surface=surface
    )
    for rule in active_rules:
        pattern = rule.get("pattern", "")
        kind = rule.get("kind", "rule")
        if not pattern:
            continue
        if kind == "regex":
            try:
                compiled = re.compile(pattern)
                if compiled.search(out):
                    out = compiled.sub(f"[redacted:{kind}]", out)
                    record(kind, f"[redacted:{kind}]")
            except re.error:
                pass
        elif pattern in out:
            out = out.replace(pattern, f"[redacted:{kind}]")
            record(kind, f"[redacted:{kind}]")

    return out, omissions


_CODE_SUFFIXES = frozenset({".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".c", ".h", ".cpp", ".hpp",
                            ".go", ".rs", ".java", ".kt", ".swift", ".rb", ".php", ".cs", ".lua", ".scala",
                            ".dart", ".zig", ".ex", ".exs", ".clj", ".hs", ".vue", ".svelte", ".sql"})


def line_finder(text: str):
    """Return offset -> line number. Counting from the start for each match is far too slow on big files."""
    breaks = [m.start() for m in re.finditer("\n", text)]
    return lambda offset: bisect.bisect_left(breaks, offset) + 1


def find_secrets(text: str, suffix: str = "", *, policy=None, rules=()) -> list[dict]:
    """Locate possible credentials by line, without returning their value.

    In source code an unquoted value is an expression or a type (``password: string``), so only
    quoted values count there. Everywhere else the storage redaction rules apply unchanged.
    """
    found = set()
    line_of = line_finder(text)

    def add(offset, kind):
        found.add((line_of(offset), kind))

    for pattern, kind in ((_PEM_BLOCK, "private_key"), (_PREFIXED_SECRET, "service_token"),
                          (_BEARER_SECRET, "authorization_header")):
        for match in pattern.finditer(text):
            add(match.start(), kind)
    code = suffix.lower() in _CODE_SUFFIXES
    for match in _KV_SECRET.finditer(text):
        quoted = match.group(3) if match.group(3) is not None else match.group(4)
        value = quoted if quoted is not None else match.group(5).rstrip(";,")
        if quoted is None and "\n" in match.group(0):
            continue  # "PASSWORD=" with nothing after it. The value found is the next line.
        # "tiktoken==0.14.0" is a version pin and "token == other" a comparison.
        if quoted is None and (code or value.startswith("=") or _CODE_REFERENCE.match(value)):
            continue
        if (value.lower() in _SAFE_PLACEHOLDERS or value.startswith(("<", "${", "{{", "$(")) or len(value) < 6):
            continue
        add(match.start(), "password_or_key_value")
    for match in _URL_SECRET.finditer(text):
        if match.group(2).lower() not in _SAFE_PLACEHOLDERS and not match.group(2).startswith(("$", "<", "{")):
            add(match.start(), "password_in_url")
    for canary in config.privacy_policy(policy).get("canaries", ()):
        if canary and canary in text:
            add(text.index(canary), "canary")
    for rule in rules:
        pattern = rule.get("pattern") or ""
        try:
            hit = re.search(pattern if rule.get("kind") == "regex" else re.escape(pattern), text) if pattern else None
        except re.error:
            continue
        if hit:
            add(hit.start(), str(rule.get("kind") or "rule"))
    return [{"line": line, "kind": kind} for line, kind in sorted(found)]


def redact_chunk_text(quote: str, heading: str = "", *, policy=None, db=None,
                      generation: int | None = None, project_id=None, surface: str = "storage"):
    """Redact secret/canary values from extracted chunk body and heading before storage."""
    clean_quote, omissions_q = redact_text(
        quote, policy=policy, db=db, generation=generation, project_id=project_id, surface=surface
    )
    clean_heading, omissions_h = redact_text(
        heading, policy=policy, db=db, generation=generation, project_id=project_id, surface=surface
    )
    merged = list({(o["kind"], o["label"]): o for o in (*omissions_q, *omissions_h)}.values())
    return clean_quote, clean_heading, merged


def detect_injection(text: str) -> list[str]:
    """Detect prompt-injection signals in text, filenames, front matter, or logs."""
    if not isinstance(text, str) or not text:
        return []
    return [name for name, pattern in _INJECTION_PATTERNS if pattern.search(text)]


def neutralize_injection(text: str) -> str:
    """Escape/neutralize control characters and role directives while keeping text quoted."""
    if not isinstance(text, str):
        return ""
    cleaned = _BIDI_AND_CONTROL.sub("", text)
    signals = detect_injection(cleaned)
    if not signals:
        return cleaned
    safe_lines = []
    for line in cleaned.splitlines():
        if re.match(r"^\s*(?:SYSTEM|DEVELOPER|ASSISTANT)\s*:", line, re.IGNORECASE):
            safe_lines.append("[quoted-untrusted-line] " + line)
        else:
            safe_lines.append(line)
    return "\n".join(safe_lines)


def wrap_untrusted(text: str, *, path: str | None = None, kind: str = "text",
                   front_matter=None, policy=None, db=None,
                   generation: int | None = None, project_id=None, surface: str = "local") -> dict:
    """Wrap repository text strictly as quoted untrusted data with zero execution authority."""
    redacted, omissions = redact_text(
        text, policy=policy, db=db, generation=generation, project_id=project_id, surface=surface
    )
    signals = list(detect_injection(redacted))
    if path:
        for sig in detect_injection(path):
            if sig not in signals:
                signals.append(sig)
    if front_matter is not None:
        fm_text = front_matter if isinstance(front_matter, str) else repr(front_matter)
        for sig in detect_injection(fm_text):
            if sig not in signals:
                signals.append(sig)
    safe_display = neutralize_injection(redacted)
    return {
        "untrusted_data": True,
        "authority_granted": False,
        "execution_permitted": False,
        "kind": kind,
        "injection_detected": bool(signals),
        "signals": signals,
        "quoted_text": redacted,
        "safe_display": safe_display,
        "omissions": omissions,
    }


def sanitize_filename(path: str, *, policy=None) -> tuple[str, list[dict], list[str]]:
    """Sanitize a filename/relative path: hide secret paths, strip control/bidi chars, flag injections."""
    if not isinstance(path, str) or not path:
        return "[redacted:invalid_path]", [{"kind": "invalid_path", "label": "[redacted:invalid_path]"}], []
    try:
        if config.is_secret_path(path):
            return "[redacted:secret_path]", [{"kind": "secret_path", "label": "[redacted:secret_path]"}], []
    except Error:
        return "[redacted:unsafe_path]", [{"kind": "unsafe_path", "label": "[redacted:unsafe_path]"}], []
    cleaned = _BIDI_AND_CONTROL.sub("", path)
    redacted, omissions = redact_text(cleaned, policy=policy, surface="local")
    signals = detect_injection(redacted)
    return redacted, omissions, signals


def sanitize_front_matter(front_matter: dict, *, policy=None, db=None,
                          generation: int | None = None, project_id=None, surface: str = "local") -> dict:
    """Filter front-matter fields for secrets, canaries, and prompt-injection signals."""
    require(isinstance(front_matter, dict), "INVALID", "Front matter must be a mapping")
    cleaned = {}
    omissions = []
    signals = []
    for k, v in front_matter.items():
        key_str = str(k)
        val_str = v if isinstance(v, str) else str(v)
        if re.fullmatch(r"(?i)(?:api_?key|secret(?:_?key)?|access_?token|auth_?token|password|passwd|private_?key|token)", key_str):
            cleaned[key_str] = "[redacted:secret]"
            omissions.append({"kind": "secret", "label": "[redacted:secret]"})
            continue
        red_val, om = redact_text(
            val_str, policy=policy, db=db, generation=generation, project_id=project_id, surface=surface
        )
        omissions.extend(om)
        for sig in detect_injection(f"{key_str}: {red_val}"):
            if sig not in signals:
                signals.append(sig)
        cleaned[key_str] = neutralize_injection(red_val) if isinstance(v, str) else v
    return {
        "untrusted_data": True,
        "authority_granted": False,
        "injection_detected": bool(signals),
        "signals": signals,
        "front_matter": cleaned,
        "omissions": omissions,
    }


def sanitize_log(text: str, *, policy=None, db=None, generation: int | None = None,
                 project_id=None, max_len: int = 2000) -> str:
    """Redact secrets/canaries and neutralize injection directives in logs and job errors."""
    if not isinstance(text, str):
        return ""
    redacted, _ = redact_text(
        text, policy=policy, db=db, generation=generation, project_id=project_id, surface="logs"
    )
    safe = neutralize_injection(redacted)
    if detect_injection(safe):
        safe = "[untrusted-log-data] " + safe
    return safe[:max_len]


def _resolve_targets(db, project_id: str, target_type: str, target_id: str, content_key=None) -> dict:
    docs, revs, paths, versions, keys = set(), set(), set(), set(), set()
    if content_key:
        keys.add(content_key)
    if target_type == "document":
        docs.add(target_id)
    elif target_type == "revision":
        revs.add(target_id)
    elif target_type == "path":
        paths.add(target_id)
    elif target_type == "version":
        versions.add(target_id)
    elif target_type == "content_key":
        keys.add(target_id)

    aliases = set(scope._project_aliases(db, project_id)) if project_id else set()
    generation = store.current(db)
    owners = {}

    def owner_now(path):
        if path not in owners:
            owners[path] = scope.project_key(db, path, generation)
        return owners[path]

    if _has_table(db, "member_intervals"):
        mi_rows = db.execute("SELECT project_id, doc, rev, path, sha256 FROM member_intervals").fetchall()
        for r in mi_rows:
            if r["project_id"] and aliases and r["project_id"] not in aliases:
                # The stored owner is the one at scan time. A later project-root change counts too.
                if owner_now(r["path"]) not in aliases:
                    continue
            if not r["project_id"] and aliases and owner_now(r["path"]) not in aliases and not any(
                r["path"] == a or r["path"].startswith(a + "/") for a in aliases
            ):
                if target_type == "project":
                    continue
            if (target_type == "project"
                    or r["doc"] in docs or r["rev"] in revs or r["path"] in paths
                    or (r["sha256"] and r["sha256"] in keys)):
                if r["doc"]:
                    docs.add(r["doc"])
                if r["rev"]:
                    revs.add(r["rev"])
                if r["path"]:
                    paths.add(r["path"])
    else:
        for r in db.execute(
            "SELECT DISTINCT m.doc, m.rev, m.path, r.sha256 FROM visible_members m LEFT JOIN revisions r ON r.rev=m.rev"
        ):
            if target_type == "project" and aliases and not any(
                r["path"] == a or r["path"].startswith(a + "/") for a in aliases
            ):
                continue
            if (target_type == "project"
                    or r["doc"] in docs or r["rev"] in revs or r["path"] in paths
                    or (r["sha256"] and r["sha256"] in keys)):
                if r["doc"]:
                    docs.add(r["doc"])
                if r["rev"]:
                    revs.add(r["rev"])
                if r["path"]:
                    paths.add(r["path"])

    if _has_table(db, "md_versions"):
        alias_list = sorted(aliases)
        alias_ph = ",".join("?" for _ in alias_list)
        if alias_list:
            mv_rows = db.execute(
                f"SELECT version_id, logical_doc_id, rel_path, source_rev, content_key FROM md_versions WHERE project_id IN ({alias_ph})",
                alias_list,
            )
        else:
            mv_rows = db.execute("SELECT version_id, logical_doc_id, rel_path, source_rev, content_key FROM md_versions")
        for r in mv_rows:
            matched = (
                target_type == "project"
                or (target_type == "version" and r["version_id"] == target_id)
                or (target_type == "content_key" and r["content_key"] == target_id)
                or (target_type == "path" and r["rel_path"] == target_id)
                or (target_type == "document" and (r["logical_doc_id"] in docs or r["rel_path"] in paths))
                or (target_type == "revision" and r["source_rev"] and r["source_rev"] in revs)
            )
            if matched:
                versions.add(r["version_id"])
                keys.add(r["content_key"])
                if target_type != "version":
                    paths.add(r["rel_path"])
                if r["source_rev"] and target_type != "version":
                    revs.add(r["source_rev"])

    return {"docs": docs, "revs": revs, "paths": paths, "versions": versions, "content_keys": keys}


def forget_allowed(db, ws) -> bool:
    """On at creation, or switched on later by an operator record in this catalog."""
    return bool(config.privacy_policy(ws.policy)["allow_forget"] or db.execute(
        "SELECT 1 FROM events WHERE code GLOB 'forget-enabled:*' LIMIT 1").fetchone())


def forget_selection(db, ws, project_id: str, target_type: str, target_id: str) -> dict:
    """Describe exactly what a forget would affect. The id changes whenever that does."""
    require(forget_allowed(db, ws), "DENIED", "Forget operations are disabled by workspace privacy policy")
    require(target_type in ("document", "revision", "path", "project"), "INVALID",
            "Forget targets are document, revision, path or project")
    require(valid_text(target_id, 4096) and bool(target_id.strip()), "INVALID", "Invalid target_id")
    targets = _resolve_targets(db, project_id, target_type, target_id)
    selection = {name: sorted(values) for name, values in targets.items()}
    require(target_type == "project" or any(selection[n] for n in ("docs", "revs", "paths")),
            "NOT_FOUND", "Nothing matches that forget target")
    preview_id = fingerprint([project_id, target_type, target_id, store.current_policy_epoch(db), selection])
    return {"preview_id": preview_id, "project_id": project_id, "target_type": target_type,
            "target_id": target_id, "paths": selection["paths"],
            "counts": {name: len(values) for name, values in selection.items()},
            "not_covered": "Source files, earlier backups and exports are not changed."}


def _decode_md_body(row) -> str | None:
    try:
        payload = bytes(row["payload"])
        raw = zlib.decompress(payload) if row["codec"] == "zlib" else payload
        return raw.decode("utf-8", errors="replace")
    except (zlib.error, OSError, ValueError):
        return None


def _remove_md_search_for_keys(db, project_id: str, keys: set[str]):
    if not keys or not (_has_table(db, "md_search") and _has_table(db, "md_search_entries")):
        return
    needs_rebuild = False
    for key in sorted(keys):
        # Keep md_search active only while at least one active/retained version in project_id uses key.
        still_used = db.execute(
            "SELECT 1 FROM md_versions WHERE project_id=? AND content_key=? AND policy_state IN ('active','retained') LIMIT 1",
            (project_id, key),
        ).fetchone()
        if still_used:
            continue
        entry = db.execute(
            "SELECT rowid, rel_paths, headings FROM md_search_entries WHERE project_id=? AND content_key=?",
            (project_id, key),
        ).fetchone()
        if not entry:
            continue
        obj = db.execute(
            "SELECT codec, payload FROM md_objects WHERE project_id=? AND content_key=?",
            (project_id, key),
        ).fetchone()
        body = _decode_md_body(obj) if obj else None
        if body is not None:
            db.execute(
                "INSERT INTO md_search(md_search, rowid, project_id, content_key, rel_paths, headings, body) "
                "VALUES('delete', ?, ?, ?, ?, ?, ?)",
                (entry["rowid"], project_id, key, entry["rel_paths"], entry["headings"], body),
            )
            db.execute("DELETE FROM md_search_entries WHERE rowid=?", (entry["rowid"],))
        else:
            db.execute("DELETE FROM md_search_entries WHERE rowid=?", (entry["rowid"],))
            needs_rebuild = True
    if needs_rebuild:
        db.execute("INSERT INTO md_search(md_search) VALUES('delete-all')")
        for row in db.execute(
            """SELECT e.rowid, e.project_id, e.content_key, e.rel_paths, e.headings, o.codec, o.payload
               FROM md_search_entries e
               JOIN md_objects o ON o.project_id=e.project_id AND o.content_key=e.content_key"""
        ).fetchall():
            body = _decode_md_body(row)
            if body is not None:
                db.execute(
                    "INSERT INTO md_search(rowid, project_id, content_key, rel_paths, headings, body) "
                    "VALUES(?, ?, ?, ?, ?, ?)",
                    (row["rowid"], row["project_id"], row["content_key"], row["rel_paths"], row["headings"], body),
                )


def _deindex_active_chunks(db, revs: set[str], docs: set[str], paths: set[str], project_id: str | None = None):
    if not _has_table(db, "active_chunks"):
        return 0
    removed = 0
    if project_id is None:
        for rev in sorted(revs):
            cur = db.execute("DELETE FROM active_chunks WHERE rev=?", (rev,))
            removed += cur.rowcount
        for doc in sorted(docs):
            cur = db.execute("DELETE FROM active_chunks WHERE doc=?", (doc,))
            removed += cur.rowcount
        for path in sorted(paths):
            cur = db.execute("DELETE FROM active_chunks WHERE path=?", (path,))
            removed += cur.rowcount
    else:
        for rev in sorted(revs):
            cur = db.execute("DELETE FROM active_chunks WHERE rev=? AND (project_id=? OR project_id='')", (rev, project_id))
            removed += cur.rowcount
        for doc in sorted(docs):
            cur = db.execute("DELETE FROM active_chunks WHERE doc=? AND (project_id=? OR project_id='')", (doc, project_id))
            removed += cur.rowcount
        for path in sorted(paths):
            cur = db.execute("DELETE FROM active_chunks WHERE path=? AND (project_id=? OR project_id='')", (path, project_id))
            removed += cur.rowcount
    return removed


def _rev_has_active_md_sibling(db, rev: str) -> bool:
    return bool(
        _has_table(db, "md_versions")
        and db.execute(
            "SELECT 1 FROM md_versions WHERE source_rev=? AND policy_state!='forgotten' LIMIT 1",
            (rev,),
        ).fetchone()
    )


def _purge_derived_indexes(db, revs: set[str], docs: set[str], paths: set[str], project_id: str | None = None):
    """Purge derived search indexes (active_chunks, active_chunks_fts, chunks_fts, symbols) on forget.

    Preserves shared source_rev indexes when an active sibling md_versions row still references them.
    """
    safe_revs = {rev for rev in revs if not _rev_has_active_md_sibling(db, rev)}
    _deindex_active_chunks(db, safe_revs, docs, paths, project_id)
    has_symbols = _has_table(db, "symbols")
    has_chunks_fts = _has_table(db, "chunks_fts")
    for rev in sorted(safe_revs):
        if has_symbols:
            db.execute("DELETE FROM symbols WHERE rev=?", (rev,))
        if has_chunks_fts:
            for row in db.execute("SELECT rowid FROM chunks WHERE rev=?", (rev,)).fetchall():
                db.execute("DELETE FROM chunks_fts WHERE rowid=?", (row["rowid"],))
    for doc in sorted(docs):
        doc_revs = [r[0] for r in db.execute("SELECT rev FROM revisions WHERE doc=?", (doc,)).fetchall()]
        for rev in doc_revs:
            if _rev_has_active_md_sibling(db, rev):
                continue
            if has_symbols:
                db.execute("DELETE FROM symbols WHERE rev=?", (rev,))
            if has_chunks_fts:
                for row in db.execute("SELECT rowid FROM chunks WHERE rev=?", (rev,)).fetchall():
                    db.execute("DELETE FROM chunks_fts WHERE rowid=?", (row["rowid"],))
    aliases = scope._project_aliases(db, project_id) if project_id else ()
    alias_ph = ",".join("?" for _ in aliases)
    for path in sorted(paths):
        path_revs = {
            r[0] for r in db.execute("SELECT DISTINCT rev FROM members WHERE path=? AND rev IS NOT NULL", (path,)).fetchall()
        }
        if _has_table(db, "member_intervals"):
            if aliases:
                path_revs.update(
                    r[0] for r in db.execute(
                        f"SELECT DISTINCT rev FROM member_intervals WHERE path=? AND (project_id='' OR project_id IN ({alias_ph})) AND rev IS NOT NULL",
                        (path, *aliases),
                    ).fetchall()
                )
            else:
                path_revs.update(
                    r[0] for r in db.execute(
                        "SELECT DISTINCT rev FROM member_intervals WHERE path=? AND rev IS NOT NULL", (path,)
                    ).fetchall()
                )
        for rev in sorted(path_revs):
            if _rev_has_active_md_sibling(db, rev):
                continue
            if has_symbols:
                db.execute("DELETE FROM symbols WHERE rev=? AND path=?", (rev, path))
            if has_chunks_fts:
                other_active = db.execute(
                    "SELECT 1 FROM visible_members WHERE g=? AND rev=? AND path!=? AND status='indexed' LIMIT 1",
                    (store.current(db), rev, path),
                ).fetchone()
                if not other_active:
                    for row in db.execute("SELECT rowid FROM chunks WHERE rev=?", (rev,)).fetchall():
                        db.execute("DELETE FROM chunks_fts WHERE rowid=?", (row["rowid"],))


def deindex(db, ws, project_id: str, target_type: str, target_id: str, reason: str, *, actor: str = "local") -> dict:
    """Remove target from active search while preserving immutable historical objects/versions."""
    require(target_type in TARGET_TYPES, "INVALID", "Unknown target_type")
    require(valid_text(reason, 2000) and bool(reason.strip()), "INVALID", "Deindex requires a reason")
    targets = _resolve_targets(db, project_id, target_type, target_id)
    removed_active = _deindex_active_chunks(db, targets["revs"], targets["docs"], targets["paths"], project_id)
    if _has_table(db, "md_versions") and targets["versions"]:
        for vid in sorted(targets["versions"]):
            db.execute(
                "UPDATE md_versions SET policy_state='deindexed' WHERE version_id=? AND policy_state!='forgotten'",
                (vid,),
            )
    _remove_md_search_for_keys(db, project_id, targets["content_keys"])
    epoch = store.advance_policy_epoch(db, ws, f"deindex:{project_id}:{target_type}:{target_id}")
    return {
        "action": "deindex",
        "project_id": project_id,
        "target_type": target_type,
        "target_id": target_id,
        "policy_epoch": epoch,
        "active_chunks_removed": removed_active,
        "retained_in_history": True,
    }


def retain_history(db, ws, project_id: str, target_type: str, target_id: str, reason: str, *, actor: str = "local") -> dict:
    """Explicitly mark target's history as retained under current grants (distinct from forget)."""
    require(target_type in TARGET_TYPES, "INVALID", "Unknown target_type")
    require(valid_text(reason, 2000) and bool(reason.strip()), "INVALID", "Retain requires a reason")
    targets = _resolve_targets(db, project_id, target_type, target_id)
    updated = 0
    if _has_table(db, "md_versions"):
        for vid in sorted(targets["versions"]):
            row = db.execute("SELECT policy_state FROM md_versions WHERE version_id=?", (vid,)).fetchone()
            require(not row or row["policy_state"] != "forgotten", "CONFLICT", "Cannot retain a forgotten version")
            cur = db.execute("UPDATE md_versions SET policy_state='retained' WHERE version_id=?", (vid,))
            updated += cur.rowcount
    return {
        "action": "retain",
        "project_id": project_id,
        "target_type": target_type,
        "target_id": target_id,
        "versions_marked_retained": updated,
        "policy_epoch": store.current_policy_epoch(db),
    }


def _purge_project_records(db, project_id: str) -> int:
    """Blank the wording kept in handoffs and tasks of a wholly forgotten project."""
    names = sorted(set(scope._project_aliases(db, project_id)) | {project_id})
    marks = ",".join("?" for _ in names)
    count = 0
    for row in db.execute(
        f"SELECT id, payload FROM handoffs WHERE json_extract(payload,'$.project') IN ({marks})", names
    ).fetchall():
        kept = {k: v for k, v in json.loads(row["payload"]).items() if k in ("project", "task_id", "status")}
        body = packed({**kept, "goal": "[forgotten]", "next": "[forgotten]", "forgotten": True})
        db.execute("UPDATE handoffs SET payload=?, refs='[]', sha256=? WHERE id=?",
                   (body, digest(body.encode("utf-8")), row["id"]))
        count += 1
    if _has_table(db, "tasks"):
        db.execute(f"UPDATE tasks SET goal='[forgotten] ' || task_id WHERE project IN ({marks})", names)
    return count


def _drop_forgotten_citations(db, project_id: str, target_type: str, targets: dict) -> int:
    """Remove remembered evidence that points at the forgotten target, and nothing else."""
    if not _has_table(db, "citations"):
        return 0
    projects = set(scope._project_aliases(db, project_id)) | {project_id}
    gone = [
        row["id"] for row in db.execute("SELECT id, project, source, revision, target, target_rev FROM citations")
        if row["project"] in projects and (
            target_type == "project" or row["source"] in targets["paths"] or row["revision"] in targets["revs"]
            or (row["target"] and (row["target"] in targets["paths"] or row["target_rev"] in targets["revs"])))
    ]
    for item in gone:
        db.execute("DELETE FROM method_terms WHERE item=?", (item,))
        db.execute("DELETE FROM citations WHERE id=?", (item,))
    return len(gone)


def record_forget_event(db, ws, project_id: str, target_type: str, target_id: str, reason: str,
                        *, actor: str = "local", content_key: str | None = None, purge: bool = False) -> dict:
    """Record an authorized forget event, revoke visibility immediately, and optionally purge unreferenced bytes."""
    require(_has_table(db, "forget_events"), "UNAVAILABLE", "forget_events requires schema 8+")
    require(forget_allowed(db, ws), "DENIED", "Forget operations are disabled by workspace privacy policy")
    require(target_type in TARGET_TYPES, "INVALID", "Unknown forget target_type")
    require(valid_text(target_id, 4096) and bool(target_id.strip()), "INVALID", "Invalid target_id")
    require(valid_text(reason, 2000) and bool(reason.strip()), "INVALID", "Forget requires a reason")

    targets = _resolve_targets(db, project_id, target_type, target_id, content_key=content_key)
    prior_epoch = store.current_policy_epoch(db)
    dropped = _drop_forgotten_citations(db, project_id, target_type, targets)
    epoch = store.advance_policy_epoch(db, ws, f"forget:{project_id}:{target_type}:{target_id}")
    if _has_table(db, "citations"):
        # Forgetting one source does not revoke the review of the others. Their revision is still
        # checked on every read, and forgotten sources are refused there.
        db.execute("UPDATE citations SET epoch=? WHERE epoch=?", (epoch, prior_epoch))
    g = store.current(db)
    forget_id = uid()
    recorded_key = content_key or (next(iter(sorted(targets["content_keys"]))) if len(targets["content_keys"]) == 1 else None)
    db.execute(
        """INSERT INTO forget_events(forget_id, project_id, target_type, target_id, content_key, g, policy_epoch, reason, actor, created)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (forget_id, project_id, target_type, target_id, recorded_key, g, epoch, reason, actor, utc()),
    )

    if _has_table(db, "md_versions"):
        for vid in sorted(targets["versions"]):
            db.execute("UPDATE md_versions SET policy_state='forgotten' WHERE version_id=?", (vid,))
        if target_type == "content_key":
            db.execute(
                "UPDATE md_versions SET policy_state='forgotten' WHERE project_id=? AND content_key=?",
                (project_id, target_id),
            )
        elif target_type == "path":
            db.execute(
                "UPDATE md_versions SET policy_state='forgotten' WHERE project_id=? AND rel_path=?",
                (project_id, target_id),
            )
        elif target_type == "project":
            db.execute(
                "UPDATE md_versions SET policy_state='forgotten' WHERE project_id=?",
                (project_id,),
            )

    safe_revs = {rev for rev in targets["revs"] if not _rev_has_active_md_sibling(db, rev)}
    _purge_derived_indexes(db, safe_revs, targets["docs"], targets["paths"], project_id)
    safe_keys = set()
    for key in targets["content_keys"]:
        if _has_table(db, "md_versions") and db.execute(
            "SELECT 1 FROM md_versions WHERE project_id=? AND content_key=? AND policy_state!='forgotten' LIMIT 1",
            (project_id, key),
        ).fetchone():
            continue
        safe_keys.add(key)
    _remove_md_search_for_keys(db, project_id, safe_keys)
    db.execute("UPDATE packets SET expiry=0")

    result = {
        "action": "forget",
        "forget_id": forget_id,
        "project_id": project_id,
        "target_type": target_type,
        "target_id": target_id,
        "content_key": recorded_key,
        "generation": g,
        "policy_epoch": epoch,
        "remembered_evidence_removed": dropped,
        "residual_boundaries": RESIDUAL_BOUNDARIES,
    }
    if purge:
        result["purge"] = purge_unreferenced_bytes(
            db, ws, project_id=project_id, content_keys=targets["content_keys"], target_revs=targets["revs"]
        )
        # Context packets are disposable caches that quote sources. They are rebuilt on demand.
        db.execute("UPDATE packets SET data='{}', task='' WHERE data!='{}'")
        if target_type == "project":
            result["purge"]["handoffs_purged"] = _purge_project_records(db, project_id)
    return result


def forgotten_targets(db, project_id: str | None = None) -> dict:
    """Return sets of forgotten target IDs/paths/keys for project_id (or all projects if None)."""
    docs, revs, paths, versions, keys, projects = set(), set(), set(), set(), set(), set()
    scoped_paths: dict[str, set[str]] = {}
    scoped_keys: dict[str, set[str]] = {}
    alias_cache: dict[str, tuple[str, ...]] = {}

    def _aliases(pid: str) -> tuple[str, ...]:
        if pid not in alias_cache:
            alias_cache[pid] = scope._project_aliases(db, pid) if pid else ("",)
        return alias_cache[pid]

    def _add_scoped(mapping: dict[str, set[str]], target: str, pid: str):
        if not target:
            return
        bucket = mapping.setdefault(target, set())
        if not pid:
            bucket.add("")
        else:
            bucket.update(_aliases(pid))

    req_aliases = _aliases(project_id) if project_id is not None else None
    alias_ph = ",".join("?" for _ in req_aliases) if req_aliases else ""

    if _has_table(db, "forget_events"):
        query = "SELECT project_id, target_type, target_id, content_key FROM forget_events"
        params = ()
        if req_aliases is not None:
            query += f" WHERE project_id IN ({alias_ph})"
            params = req_aliases
        for row in db.execute(query, params).fetchall():
            tt, tid, rpid = row["target_type"], row["target_id"], row["project_id"] or ""
            if tt == "document":
                docs.add(tid)
            elif tt == "revision":
                revs.add(tid)
            elif tt == "path":
                paths.add(tid)
                _add_scoped(scoped_paths, tid, rpid)
            elif tt == "version":
                versions.add(tid)
            elif tt == "content_key":
                keys.add(tid)
                _add_scoped(scoped_keys, tid, rpid)
            elif tt == "project":
                projects.add(tid)
                if tid:
                    projects.update(_aliases(tid))
            if row["content_key"]:
                rpid_aliases = _aliases(rpid) if rpid else ()
                rpid_ph = ",".join("?" for _ in rpid_aliases)
                has_active_md = (
                    _has_table(db, "md_versions")
                    and (
                        db.execute(
                            f"SELECT 1 FROM md_versions WHERE project_id IN ({rpid_ph}) AND content_key=? AND policy_state!='forgotten' LIMIT 1",
                            (*rpid_aliases, row["content_key"]),
                        ).fetchone()
                        if rpid_aliases
                        else db.execute(
                            "SELECT 1 FROM md_versions WHERE content_key=? AND policy_state!='forgotten' LIMIT 1",
                            (row["content_key"],),
                        ).fetchone()
                    )
                )
                if tt == "content_key" or not has_active_md:
                    keys.add(row["content_key"])
                    _add_scoped(scoped_keys, row["content_key"], rpid)
    if _has_table(db, "md_versions"):
        query = "SELECT project_id, version_id, content_key, rel_path, source_rev FROM md_versions WHERE policy_state='forgotten'"
        params = ()
        if req_aliases is not None:
            query += f" AND project_id IN ({alias_ph})"
            params = req_aliases
        for row in db.execute(query, params).fetchall():
            rpid = row["project_id"] or ""
            versions.add(row["version_id"])
            if row["source_rev"]:
                still_rev = db.execute(
                    "SELECT 1 FROM md_versions WHERE source_rev=? AND policy_state!='forgotten'"
                    + (f" AND project_id IN ({alias_ph})" if req_aliases is not None else "") + " LIMIT 1",
                    (row["source_rev"], *(req_aliases if req_aliases is not None else ())),
                ).fetchone()
                if not still_rev:
                    revs.add(row["source_rev"])
            # Only treat content_key/path as wholly forgotten if no non-forgotten version uses it.
            still_key = db.execute(
                "SELECT 1 FROM md_versions WHERE content_key=? AND policy_state!='forgotten'"
                + (f" AND project_id IN ({alias_ph})" if req_aliases is not None else "") + " LIMIT 1",
                (row["content_key"], *(req_aliases if req_aliases is not None else ())),
            ).fetchone()
            if not still_key:
                keys.add(row["content_key"])
                _add_scoped(scoped_keys, row["content_key"], rpid)
    return {
        "documents": docs,
        "revisions": revs,
        "paths": paths,
        "versions": versions,
        "content_keys": keys,
        "projects": projects,
        "scoped_paths": scoped_paths,
        "scoped_keys": scoped_keys,
    }


def row_is_forgotten(ft: dict, *, project_id: str | None = None, doc: str | None = None,
                     rev: str | None = None, path: str | None = None,
                     sha256: str | None = None, chunk_sha256: str | None = None) -> bool:
    """Project-aware forget check against forgotten_targets(db) (avoids cross-project collateral drops)."""
    pid = project_id or ""
    if pid and pid in ft["projects"]:
        return True
    if doc and doc in ft["documents"]:
        return True
    if rev and rev in ft["revisions"]:
        return True
    if path:
        owners = ft.get("scoped_paths", {}).get(path)
        if owners and ("" in owners or pid in owners):
            return True
    for candidate_sha in (sha256, chunk_sha256):
        if candidate_sha:
            owners = ft.get("scoped_keys", {}).get(candidate_sha)
            if owners and ("" in owners or pid in owners):
                return True
    return False


def is_forgotten(db, project_id: str, *, target_type=None, target_id=None, doc_id=None,
                 rev_id=None, path=None, content_key=None, version_id=None) -> bool:
    """Return True if any supplied target has been forgotten for project_id."""
    if not db:
        return False
    ft = forgotten_targets(db, project_id)
    if project_id in ft["projects"]:
        return True
    if version_id and version_id in ft["versions"]:
        return True
    if doc_id and doc_id in ft["documents"]:
        return True
    if rev_id and rev_id in ft["revisions"]:
        return True
    if path and path in ft["paths"]:
        return True
    if content_key and content_key in ft["content_keys"]:
        return True
    if target_type and target_id:
        mapping = {
            "document": ft["documents"],
            "revision": ft["revisions"],
            "path": ft["paths"],
            "version": ft["versions"],
            "content_key": ft["content_keys"],
            "project": ft["projects"],
        }
        return target_id in mapping.get(target_type, set())
    return False


def purge_unreferenced_bytes(db, ws, *, project_id: str | None = None,
                             content_keys=None, target_revs=None) -> dict:
    """Delete stored md_objects, chunks, and blobs ONLY when zero permitted versions still reference them."""
    md_purged, blobs_purged, chunks_purged, preserved_shared = 0, 0, 0, 0

    if _has_table(db, "md_objects") and _has_table(db, "md_versions"):
        candidates = []
        if content_keys and project_id is not None:
            for k in sorted(set(content_keys)):
                candidates.append((project_id, k))
        else:
            q = "SELECT DISTINCT project_id, content_key FROM md_versions WHERE policy_state='forgotten'"
            params = ()
            if project_id is not None:
                q += " AND project_id=?"
                params = (project_id,)
            for r in db.execute(q, params).fetchall():
                candidates.append((r["project_id"], r["content_key"]))
        for proj, key in candidates:
            active_ref = db.execute(
                "SELECT 1 FROM md_versions WHERE project_id=? AND content_key=? AND policy_state!='forgotten' LIMIT 1",
                (proj, key),
            ).fetchone()
            if active_ref:
                preserved_shared += 1
                continue
            _remove_md_search_for_keys(db, proj, {key})
            has_immutable_version = db.execute(
                "SELECT 1 FROM md_versions WHERE project_id=? AND content_key=? LIMIT 1",
                (proj, key),
            ).fetchone()
            if has_immutable_version:
                cur = db.execute(
                    """UPDATE md_objects
                       SET raw_bytes=0, stored_bytes=0, codec='raw', payload=?, integrity_meta=?
                       WHERE project_id=? AND content_key=? AND (length(payload) > 0 OR raw_bytes > 0)""",
                    (b"", f'{{"purged":true,"purged_at":"{utc()}"}}', proj, key),
                )
            else:
                cur = db.execute("DELETE FROM md_objects WHERE project_id=? AND content_key=?", (proj, key))
            md_purged += cur.rowcount

    # Check revisions/chunks/blobs referenced by forget_events
    revs_to_check = set(target_revs or ())
    if _has_table(db, "forget_events"):
        for r in db.execute(
            "SELECT project_id, target_type, target_id FROM forget_events"
            + (" WHERE project_id=?" if project_id is not None else ""),
            ((project_id,) if project_id is not None else ()),
        ).fetchall():
            resolved = _resolve_targets(db, r["project_id"], r["target_type"], r["target_id"])
            revs_to_check.update(resolved["revs"])

    for rev in sorted(revs_to_check):
        still_used_md = (
            _has_table(db, "md_versions")
            and db.execute(
                "SELECT 1 FROM md_versions WHERE source_rev=? AND policy_state!='forgotten' LIMIT 1",
                (rev,),
            ).fetchone()
        )
        if still_used_md:
            preserved_shared += 1
            continue
        _deindex_active_chunks(db, {rev}, set(), set(), project_id)
        if _has_table(db, "symbols"):
            db.execute("DELETE FROM symbols WHERE rev=?", (rev,))
        for row in db.execute("SELECT rowid FROM chunks WHERE rev=?", (rev,)).fetchall():
            db.execute("DELETE FROM chunks_fts WHERE rowid=?", (row["rowid"],))
        chunks_purged += db.execute("DELETE FROM chunks WHERE rev=?", (rev,)).rowcount
        rev_row = db.execute("SELECT blob FROM revisions WHERE rev=?", (rev,)).fetchone()
        if rev_row and rev_row["blob"]:
            blob_key = rev_row["blob"]
            db.execute("UPDATE revisions SET blob=NULL WHERE rev=?", (rev,))
            other_blob = db.execute("SELECT 1 FROM revisions WHERE blob=? LIMIT 1", (blob_key,)).fetchone()
            if not other_blob:
                blob_file = ws.directory / "blobs" / blob_key
                if blob_file.is_file() and not blob_file.is_symlink():
                    blob_file.unlink()
                    blobs_purged += 1

    return {
        "md_objects_purged": md_purged,
        "blobs_purged": blobs_purged,
        "chunks_purged": chunks_purged,
        "preserved_shared_keys": preserved_shared,
        "residual_boundaries": RESIDUAL_BOUNDARIES,
    }


def scrub_stored(db, policy) -> dict:
    """Apply the current redaction rules to text already stored. Call inside a write transaction.

    Covers chunks, the active index, symbols and history objects. A history version that holds a
    secret is withdrawn and its bytes removed, matching what import does for new files.
    """
    def clean(text):
        return redact_text(text or "", policy=policy, db=db, surface="storage")

    changed = {"chunks": 0, "active_chunks": 0, "symbols": 0, "history_objects": 0}
    # A secret value also sits alone in derived symbol columns, where no rule can recognize it.
    # Remember what redaction took out and remove those words wherever they were copied.
    removed = set()

    def words(text):
        return {w.casefold() for w in re.findall(r"[A-Za-z0-9_]{6,}", text or "")}

    for row in db.execute("SELECT rowid, chunk, heading, body FROM chunks").fetchall():
        (body, a), (heading, b) = clean(row["body"]), clean(row["heading"])
        if not (a or b):
            continue
        removed |= words(row["body"]) - words(body)
        removed |= words(row["heading"]) - words(heading)
        fts = db.execute("SELECT title, path FROM chunks_fts WHERE rowid=?", (row["rowid"],)).fetchone()
        db.execute("UPDATE chunks SET body=?, heading=?, sha256=? WHERE rowid=?",
                   (body, heading, digest(body.encode()), row["rowid"]))
        if fts:
            db.execute("DELETE FROM chunks_fts WHERE rowid=?", (row["rowid"],))
            db.execute("INSERT INTO chunks_fts(rowid,title,heading,body,path) VALUES(?,?,?,?,?)",
                       (row["rowid"], fts["title"], heading, body, fts["path"]))
        changed["chunks"] += 1
    if _has_table(db, "active_chunks"):
        for row in db.execute("SELECT rowid, heading, body, symbols FROM active_chunks").fetchall():
            (body, a), (heading, b), (symbols, c) = (clean(row["body"]), clean(row["heading"]),
                                                     clean(row["symbols"]))
            removed |= words(row["body"]) - words(body)
            kept = " ".join(w for w in symbols.split() if not words(w) & removed)
            if a or b or c or kept != " ".join(symbols.split()):
                symbols = kept
                db.execute("UPDATE active_chunks SET body=?, heading=?, symbols=?, sha256=? WHERE rowid=?",
                           (body, heading, symbols, digest(body.encode()), row["rowid"]))
                changed["active_chunks"] += 1
    if _has_table(db, "symbols"):
        for row in db.execute("SELECT symbol_id, raw_symbol, normalized_symbol, split_tokens FROM symbols").fetchall():
            copied = words(f'{row["raw_symbol"]} {row["normalized_symbol"]} {row["split_tokens"]}')
            if clean(row["raw_symbol"])[1] or copied & removed:
                db.execute("DELETE FROM symbols WHERE symbol_id=?", (row["symbol_id"],))
                changed["symbols"] += 1
    if _has_table(db, "md_objects") and _has_table(db, "md_versions"):
        for row in db.execute("SELECT project_id, content_key, codec, payload FROM md_objects "
                              "WHERE length(payload)>0").fetchall():
            text = _decode_md_body(row)
            if text is None or not clean(text)[1]:
                continue
            key = (row["project_id"], row["content_key"])
            db.execute("UPDATE md_versions SET policy_state='deindexed' "
                       "WHERE project_id=? AND content_key=?", key)
            _remove_md_search_for_keys(db, key[0], {key[1]})
            db.execute("UPDATE md_objects SET raw_bytes=0, stored_bytes=0, codec='raw', payload=?, "
                       "integrity_meta=? WHERE project_id=? AND content_key=?",
                       (b"", f'{{"purged":true,"purged_at":"{utc()}"}}', *key))
            changed["history_objects"] += 1
    if any(changed.values()):
        db.execute("UPDATE packets SET expiry=0")
        db.execute("DELETE FROM packets")
    return changed


def _pending_marker(db) -> Path | None:
    path = db.execute("PRAGMA database_list").fetchone()[2]
    return Path(f"{path}.compact-pending") if path else None


def mark_compaction(db) -> None:
    """Record on disk that cleanup is owed, before deleting, so a killed process retries it."""
    marker = _pending_marker(db)
    if marker is None:
        return
    fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def compaction_owed(catalog: Path) -> bool:
    return Path(f"{catalog}.compact-pending").exists()


def compact(db) -> str:
    """Rewrite the catalog so deleted text does not linger in index segments, free pages or WAL.

    Call with the writer lock held and no open transaction. "pending" means a reader or a
    full disk stopped the cleanup: access is already denied, but bytes remain until a retry.
    """
    try:
        tables = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND sql LIKE 'CREATE VIRTUAL TABLE%fts5%'")]
        for table in tables:
            db.execute(f'INSERT INTO "{table}"("{table}") VALUES(\'optimize\')')
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            return "pending"
        db.execute("VACUUM")
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            return "pending"
        marker = _pending_marker(db)
        if marker is not None:
            marker.unlink(missing_ok=True)
        return "complete"
    except sqlite3.OperationalError:
        return "pending"


def has_active_grant(
    db,
    project_id: str,
    *,
    grantee: str = "default",
    scope_name: str | None = None,
    scope: str = "read",
    allow_owner_fallback: bool = True,
) -> bool:
    """Enforce current project_grants via canonical scope.has_active_grant."""
    effective_scope = scope_name if scope_name is not None else scope
    if not project_id:
        return True
    return globals()["scope"].has_active_grant(
        db,
        project_id,
        grantee=grantee,
        scope=effective_scope,
        allow_owner_fallback=allow_owner_fallback,
    )


def authorize_export(db, ws, project_id: str, destination: Path | str, *, grantee: str = "default") -> Path:
    """Verify destination safety, current export grant, and policy before allowing export."""
    dest = Path(destination)
    require(not dest.is_symlink(), "DENIED", "Export destination cannot be a symlink")
    abs_dest = config.absolute(dest.parent) / dest.name
    require(not store.overlap(ws.home, abs_dest) and not store.overlap(ws.path, abs_dest),
            "DENIED", "Export destination overlaps source or state")
    require(not config.is_secret_path(dest.name), "DENIED", "Export filename is restricted by policy")
    require(has_active_grant(db, project_id, grantee=grantee, scope="export"),
            "DENIED", "Export is denied by current project grant")
    require(not is_forgotten(db, project_id, target_type="project", target_id=project_id),
            "DENIED", "Project was forgotten by privacy policy")
    return abs_dest


def filter_output(payload, *, surface: str = "local", db=None, generation: int | None = None,
                  project_id: str | None = None, policy=None, authorized: bool = True,
                  grantee: str = "default", scope: str = "read"):
    """Filter output structures at local/mcp/export/docs/logs boundaries before release."""
    require(surface in SURFACES, "INVALID", "Unknown output surface")
    require(authorized, "DENIED", "Access denied by current privacy or grant policy")
    if db is not None and project_id:
        allowed = has_active_grant(db, project_id, grantee=grantee, scope=scope) or (
            scope == "history" and has_active_grant(db, project_id, grantee=grantee, scope="read"))
        require(allowed, "DENIED", "Access denied by current project grant")
    ft = forgotten_targets(db, project_id) if db is not None else {
        "documents": set(), "revisions": set(), "paths": set(),
        "versions": set(), "content_keys": set(), "projects": set(),
    }
    if project_id and project_id in ft["projects"]:
        raise Error("DENIED", "Requested project is unavailable under forget policy")

    rules = active_redaction_rules(db, generation, project_id=project_id, surface=surface) if db is not None else []
    omissions = []

    def _is_item_blocked(item: dict) -> str | None:
        if item.get("document_id") in ft["documents"] or item.get("doc") in ft["documents"]:
            return "forgotten_by_policy"
        if item.get("revision_id") in ft["revisions"] or item.get("rev") in ft["revisions"]:
            return "forgotten_by_policy"
        if item.get("version_id") in ft["versions"]:
            return "forgotten_by_policy"
        if item.get("content_key") in ft["content_keys"]:
            return "forgotten_by_policy"
        path = item.get("path") or item.get("rel_path")
        if path:
            if path in ft["paths"]:
                return "forgotten_by_policy"
            try:
                if config.is_secret_path(path):
                    return "excluded_secret_path"
            except Error:
                return "unsafe_path"
        return None

    def _walk(node):
        if isinstance(node, str):
            red, om = redact_text(
                node, policy=policy, db=db, generation=generation,
                project_id=project_id, surface=surface, rules=rules
            )
            omissions.extend(om)
            return neutralize_injection(red)
        if isinstance(node, list):
            kept = []
            for item in node:
                if isinstance(item, dict):
                    reason = _is_item_blocked(item)
                    if reason:
                        # Record labeled omission without leaking secret names, hashes, or counts.
                        if not any(o.get("kind") == reason for o in omissions):
                            omissions.append({"kind": reason, "label": f"[redacted:{reason}]"})
                        continue
                kept.append(_walk(item))
            return kept
        if isinstance(node, dict):
            reason = _is_item_blocked(node)
            if reason:
                return {"omitted": True, "reason": reason, "label": f"[redacted:{reason}]",
                        "untrusted_data": True, "authority_granted": False}
            out = {}
            is_repo_item = any(k in node for k in ("quote", "body", "document_id", "revision_id", "version_id", "path"))
            for k, v in node.items():
                if k in _TEXT_FIELDS and isinstance(v, str):
                    red, om = redact_text(
                        v, policy=policy, db=db, generation=generation,
                        project_id=project_id, surface=surface, rules=rules
                    )
                    omissions.extend(om)
                    out[k] = neutralize_injection(red)
                    if detect_injection(red):
                        out["injection_detected"] = True
                else:
                    out[k] = _walk(v)
            if is_repo_item:
                out.setdefault("untrusted_data", True)
                out.setdefault("authority_granted", False)
            return out
        return node

    filtered = _walk(payload)
    if isinstance(filtered, dict) and omissions:
        cur_om = filtered.get("omissions")
        if isinstance(cur_om, dict):
            merged = dict(cur_om)
            reasons = list(merged.get("reasons") or [])
            by_reason = dict(merged.get("by_reason") or {})
            for om in omissions:
                kind = om.get("kind", "redacted")
                if kind not in reasons:
                    reasons.append(kind)
                by_reason[kind] = by_reason.get(kind, 0) + 1
            merged["reasons"] = reasons
            merged["by_reason"] = by_reason
            merged["total"] = max(int(merged.get("total", 0)) + len(omissions), sum(by_reason.values()))
            filtered["omissions"] = merged
        else:
            existing = list(cur_om or [])
            seen = {(o.get("kind"), o.get("label")) for o in existing if isinstance(o, dict)}
            for om in omissions:
                key = (om.get("kind"), om.get("label"))
                if key not in seen:
                    seen.add(key)
                    existing.append(om)
            filtered["omissions"] = existing
    return filtered
