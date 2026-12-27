"""Opt-in polling and periodic full reconciliation."""
import hashlib
import os
import time

from .access import signature

POLL_INTERVAL = 30
FULL_INTERVAL = 86400
COALESCE = 2


def summary(ws):
    hashed = hashlib.sha256()
    with ws.source() as source:
        for path, st, reason in source.walk():
            hashed.update(os.fsencode(path))
            hashed.update(b"\x00")
            hashed.update(repr((signature(st) if st else None, reason)).encode())
            hashed.update(b"\x00")
    return hashed.hexdigest()


class Reconciler:
    def __init__(self, ws, scan, clock=time.monotonic, pause=time.sleep):
        self.ws, self.scan, self.clock, self.pause = ws, scan, clock, pause
        self.last_full = None
        self.last_summary = None

    def check(self):
        observed = summary(self.ws)
        now = self.clock()
        full = self.last_full is None or now - self.last_full >= FULL_INTERVAL
        if full or self.last_summary != observed:
            if not full:
                self.pause(COALESCE)
            result = self.scan(True, full)
            if full:
                self.last_full = now
            # Keep the pre-scan baseline so mid-scan changes cause another reconciliation.
            self.last_summary = observed
            return result
        return None
