from .base import capabilities


def observe(version=None):
    return capabilities("codex", version)
