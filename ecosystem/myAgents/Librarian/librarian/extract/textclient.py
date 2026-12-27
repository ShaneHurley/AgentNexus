"""Parent side of the persistent text parser: deadline, memory watchdog, output cap, restart."""
import atexit
import json
import os
import select
import subprocess
import sys
import tempfile
import threading
import time

from .textworker import HEADER, REPLY

FILE_TIMEOUT_S = 60
RSS_LIMIT = 768 * 1024**2
OUTPUT_LIMIT = 128 * 1024**2


class ParserFailed(Exception):
    pass


class _Worker:
    def __init__(self, command):
        self.owner = os.getpid()
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={"PYTHONUTF8": "1"}, cwd=tempfile.gettempdir(), start_new_session=True,
        )
        os.set_blocking(self.process.stdin.fileno(), False)

    def alive(self):
        return self.owner == os.getpid() and self.process.poll() is None

    def stop(self):
        if self.owner != os.getpid():
            return  # a forked child must not touch its parent's worker
        self.process.kill()
        self.process.wait()
        for stream in (self.process.stdin, self.process.stdout):
            stream.close()

    def exchange(self, message, limit_s, rss):
        """Send one request and read its reply without ever blocking past the deadline."""
        sink, source = self.process.stdin.fileno(), self.process.stdout.fileno()
        pending, reply = memoryview(message), bytearray()
        deadline = time.monotonic() + limit_s
        next_rss = time.monotonic() + 0.2
        while True:
            now = time.monotonic()
            if now > deadline:
                raise TimeoutError
            if now >= next_rss:
                next_rss = now + 0.2
                if rss(self.process.pid) > RSS_LIMIT:
                    raise ParserFailed("memory")
            readable, writable, _ = select.select([source], [sink] if pending else [], [], 0.1)
            if writable:
                pending = pending[os.write(sink, pending[:65536]):]
            if readable:
                block = os.read(source, 1024**2)
                if not block:
                    raise ParserFailed("exited")
                reply += block
                if len(reply) >= REPLY.size:
                    length = REPLY.unpack_from(reply)[0]
                    if length > OUTPUT_LIMIT:
                        raise ParserFailed("output")
                    if len(reply) >= REPLY.size + length:
                        return bytes(reply[REPLY.size:REPLY.size + length])


_lock = threading.Lock()
_worker = None


def _stop():
    global _worker
    if _worker is not None:
        _worker.stop()
        _worker = None


atexit.register(_stop)


def parse(command, raw, suffix, *, rss, limit_s=FILE_TIMEOUT_S):
    """Return (chunks, reason). There is no in-process fallback: a broken worker is a failure."""
    global _worker
    name = suffix.encode("ascii", "replace")[:255]
    message = HEADER.pack(len(name), len(raw)) + name + raw
    with _lock:
        try:
            if _worker is None or not _worker.alive():
                _stop()
                _worker = _Worker(command)
            result = json.loads(_worker.exchange(message, limit_s, rss))
            return result["chunks"], result["reason"]
        except TimeoutError:
            _stop()
            return [], "parser-timeout"
        except (ParserFailed, OSError, ValueError, KeyError, TypeError):
            _stop()
            return [], "parser-failure"
