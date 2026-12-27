"""One small module per host: build the command, parse its output. Registry below."""
from . import agy, claude, codex, cursor

HOSTS = {"claude": claude, "codex": codex, "cursor": cursor, "agy": agy}
