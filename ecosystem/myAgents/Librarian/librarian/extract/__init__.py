"""Supported file formats. Office extraction requires trusted input."""
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import threading
import time

from .. import config, privacy
from . import textclient

TEXT = {".txt", ".md", ".py", ".rst", ".toml", ".ini", ".cfg", ".yml", ".yaml",
        ".json", ".jsonl", ".csv", ".tsv", ".js", ".jsx", ".ts", ".tsx", ".mjs",
        ".c", ".h", ".cpp", ".hpp", ".go", ".rs", ".java", ".kt", ".swift",
        ".rb", ".php", ".sh", ".zsh", ".fish", ".sql", ".css", ".html", ".xml",
        ".vue", ".svelte", ".cs", ".lua", ".r", ".scala", ".dart", ".zig", ".tf",
        ".ps1", ".pl", ".ex", ".exs", ".clj", ".hs"}
OFFICE = {".pdf", ".docx"}
BARE = {"readme", "license", "makefile", "dockerfile", "changelog"}


def _sanitize_chunks(chunks, *, policy=None):
    sanitized = []
    for loc, quote, heading in chunks:
        clean_quote, clean_heading, _ = privacy.redact_chunk_text(
            quote, heading, policy=policy, surface="storage"
        )
        if clean_quote:
            sanitized.append((loc, clean_quote[:2400], clean_heading[:600]))
    return sanitized


def _redact_source(raw, *, policy=None) -> bytes:
    """Redact the whole text first: a secret split across two chunks matches in neither."""
    text = raw.decode("utf-8-sig")
    clean, found = privacy.redact_text(text, policy=policy, surface="storage")
    return clean.encode() if found else raw


def extract(raw, suffix, directory, *, trusted_office=True, policy=None, rel_path=None, timeout=None):
    if rel_path is not None:
        try:
            if config.is_secret_path(rel_path):
                return [], "excluded-secret-path"
        except Exception:
            return [], "unsafe-path"
    priv = config.privacy_policy(policy)
    max_bytes = priv["office_max_bytes"] if suffix in OFFICE else config.MAX_INPUT
    if len(raw) > max_bytes:
        return [], "input-limit"
    if suffix not in OFFICE:
        try:
            redacted = _redact_source(raw, policy=policy)
        except UnicodeError:
            return [], "invalid-utf8"
        chunks, reason = textclient.parse(_TEXT_COMMAND, redacted, suffix, rss=_rss_bytes,
                                          limit_s=timeout or textclient.FILE_TIMEOUT_S)
        return _sanitize_chunks(chunks, policy=policy), reason
    if not trusted_office:
        return [], "trusted-office-disabled"
    limit_s = min(max(1, int(timeout if timeout is not None else priv["office_timeout_s"])), 60)
    try:
        returncode, stdout = _run_worker(raw, suffix, directory, limit_s)
        if returncode or stdout is None:
            return [], "parser-failure"
        result = json.loads(stdout)
        chunks, reason = result["chunks"], result["reason"]
        if not isinstance(chunks, list) or any(
            not isinstance(item, list) or len(item) != 3 or not isinstance(item[0], dict)
            or not isinstance(item[1], str) or not 0 < len(item[1]) <= 2400
            or not isinstance(item[2], str) for item in chunks
        ):
            return [], "parser-failure"
        return _sanitize_chunks(chunks, policy=policy), reason
    except subprocess.TimeoutExpired:
        return [], "parser-timeout"
    except (ValueError, KeyError, TypeError, OSError):
        return [], "parser-failure"


# The worker must run the very same package as its parent, even under -I (which ignores PYTHONPATH
# and .pth files), so a stale copy elsewhere on the machine can never be what parses a document.
_PACKAGE_ROOT = Path(__file__).resolve().parents[2]
_WORKER_BOOT = (
    "import runpy, sys; sys.path.insert(0, {root!r}); "
    "runpy.run_module('librarian.extract.worker', run_name='__main__', alter_sys=True)"
)
_TEXT_COMMAND = [sys.executable, "-I", "-B", "-c",
                 _WORKER_BOOT.format(root=str(_PACKAGE_ROOT)).replace(".worker'", ".textworker'")]
WORKER_RSS_LIMIT = 768 * 1024**2
WORKER_OUTPUT_LIMIT = 128 * 1024**2


def python_syntax(raw, mode):
    """(items, reason) for ".pyast" declarations or ".pyrefs" references, from the confined worker."""
    return textclient.parse(_TEXT_COMMAND, raw, mode, rss=_rss_bytes)


def _rss_bytes(pid):
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=2)
        return int(out.stdout.strip() or 0) * 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def _kill_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            process.kill()
        except OSError:
            pass


def _run_worker(raw, suffix, directory, limit_s, *, rss_limit=None, output_limit=None):
    """Run the parser worker with a wall-clock deadline, a parent-side RSS watchdog (RLIMIT_AS does
    not work on macOS), and a streaming stdout cap. Returns (returncode, stdout bytes or None)."""
    rss_limit = WORKER_RSS_LIMIT if rss_limit is None else rss_limit
    output_limit = WORKER_OUTPUT_LIMIT if output_limit is None else output_limit
    process = subprocess.Popen(
        [sys.executable, "-I", "-c", _WORKER_BOOT.format(root=str(_PACKAGE_ROOT)), suffix],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "HOME": str(directory)},
        cwd=directory, start_new_session=True,
    )

    def feed():
        try:
            process.stdin.write(raw)
        except OSError:
            pass
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass

    threading.Thread(target=feed, daemon=True).start()
    deadline = time.monotonic() + limit_s
    next_rss = 0.0
    chunks, total = [], 0
    fd = process.stdout.fileno()
    try:
        while True:
            now = time.monotonic()
            if now > deadline:
                _kill_group(process)
                raise subprocess.TimeoutExpired(process.args, limit_s)
            if now >= next_rss:
                next_rss = now + 0.2
                if _rss_bytes(process.pid) > rss_limit:
                    _kill_group(process)
                    return 1, None
            ready, _, _ = select.select([fd], [], [], 0.1)
            if ready:
                block = os.read(fd, 1024 ** 2)
                if not block:
                    break
                total += len(block)
                if total > output_limit:
                    _kill_group(process)
                    return 1, None
                chunks.append(block)
            elif process.poll() is not None:
                # Drain anything left after exit.
                while True:
                    block = os.read(fd, 1024 ** 2)
                    if not block:
                        break
                    total += len(block)
                    if total > output_limit:
                        return 1, None
                    chunks.append(block)
                break
        returncode = process.wait(timeout=max(1, deadline - time.monotonic()))
        return returncode, b"".join(chunks)
    finally:
        if process.poll() is None:
            _kill_group(process)
            process.wait()
        process.stdout.close()
