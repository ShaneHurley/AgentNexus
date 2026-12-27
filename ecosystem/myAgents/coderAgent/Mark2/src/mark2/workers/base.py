"""Bounded argv execution and explicit snapshot materialization."""
from __future__ import annotations

import os
from pathlib import Path
import selectors
import signal
import subprocess
import time

from ..errors import Mark2Error, require
from ..project import inventory
from ..util import confined, digest


def materialize(root, destination, inputs, baseline):
    for name in inputs:
        require(name in baseline and "hash" in baseline[name], "SNAPSHOT_INPUT", "Required input is missing, excluded or a symlink: " + name)
    for name, metadata in baseline.items():
        require("hash" in metadata, "SNAPSHOT_SYMLINK", "Verification snapshot includes a symlink; provide a supported sanitized input")
        source = confined(root, name)
        data = source.read_bytes()
        require(digest(data) == metadata["hash"], "SNAPSHOT_STALE", "Input changed while copying snapshot")
        target = confined(destination, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o700 if metadata["executable"] else 0o600)


def execute_argv(argv, cwd, timeout, *, cancelled=lambda: False, max_output_bytes=4_000_000):
    require(argv and all(isinstance(arg, str) and "\x00" not in arg for arg in argv), "COMMAND_INVALID", "Expected a structured argv array")
    require(0 < timeout <= 1800, "COMMAND_TIMEOUT", "Command timeout is out of bounds")
    environment = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "LC_ALL", "SYSTEMROOT", "WINDIR", "TMPDIR"}}
    environment.update(PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    chunks = {"stdout": bytearray(), "stderr": bytearray()}
    started = time.monotonic()
    outcome = "final"
    truncated = False
    process = subprocess.Popen(argv, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        with selectors.DefaultSelector() as selector:
            for key in chunks:
                selector.register(getattr(process, key), selectors.EVENT_READ, key)
            while selector.get_map():
                if cancelled():
                    outcome = "cancelled"
                    break
                if time.monotonic() - started >= timeout:
                    outcome = "partial"
                    break
                for entry, _ in selector.select(0.05):
                    data = os.read(entry.fileobj.fileno(), 65536)
                    if not data:
                        selector.unregister(entry.fileobj)
                        continue
                    space = max_output_bytes - sum(map(len, chunks.values()))
                    chunks[entry.data].extend(data[:max(0, space)])
                    if len(data) > space:
                        truncated = True
                        outcome = "partial"
                        break
                if truncated:
                    break
        if outcome == "final":
            remaining = timeout - (time.monotonic() - started)
            try:
                process.wait(timeout=max(.01, remaining))
            except subprocess.TimeoutExpired:
                outcome = "partial"
        return {"exit_code": process.returncode, "stdout": bytes(chunks["stdout"]), "stderr": bytes(chunks["stderr"]),
                "outcome": outcome, "truncated": truncated, "elapsed_seconds": time.monotonic() - started}
    finally:
        # Descendants may survive a normal parent exit; always terminate its group.
        if os.name == "posix":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        elif process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()
