from .base import capabilities


def observe(version=None):
    return capabilities("claude-code", version)
