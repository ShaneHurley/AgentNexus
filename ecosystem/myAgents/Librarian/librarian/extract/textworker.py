"""Long-lived private parser for text, Markdown and Python sources.

One process serves many files so a scan does not pay an interpreter start per file. It holds
no file access: bytes arrive on stdin and chunks leave on stdout, each with a length prefix.
"""
import ast
import json
import re  # noqa: F401  (loaded before confinement)
import resource
import struct
import sys

from .confine import confine
from .text import text_chunks

HEADER = struct.Struct(">BI")  # suffix length, payload length
REPLY = struct.Struct(">I")
CPU_SECONDS_PER_FILE = 30


def outline(raw):
    """Declared names with their line numbers, in syntax-tree walk order."""
    found = []
    for node in ast.walk(ast.parse(raw.decode("utf-8-sig"))):
        line = getattr(node, "lineno", None)
        if line is None:
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.append([line, node.name, "function"])
        elif isinstance(node, ast.ClassDef):
            found.append([line, node.name, "class"])
        elif isinstance(node, ast.Assign):
            found += [[line, t.id, "variable"] for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            found.append([line, node.target.id, "variable"])
    return found


def references(raw):
    """String literals (kind "text") and calls, for move previews, in walk order."""
    found = []
    for node in ast.walk(ast.parse(raw.decode("utf-8-sig"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append(["text", node.value, 0])
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            computed = bool(node.args) and not isinstance(node.args[0], ast.Constant)
            found.append(["computed-call" if computed else "call", name, getattr(node, "lineno", 0)])
    return found


MODES = {".pyast": outline, ".pyrefs": references}


def parse(raw, suffix):
    try:
        if suffix in MODES:
            return {"chunks": MODES[suffix](raw), "reason": None}
        return {"chunks": list(text_chunks(raw, suffix)), "reason": None}
    except UnicodeError:
        return {"chunks": [], "reason": "invalid-utf8"}
    except ValueError as error:
        return {"chunks": [], "reason": str(error)}
    except SyntaxError:
        return {"chunks": [], "reason": "syntax-error"}
    except (MemoryError, RecursionError):
        return {"chunks": [], "reason": "parser-failure"}


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    sys.dont_write_bytecode = True
    # Touch every lazy import before confinement: afterwards nothing can be loaded from disk.
    parse("\ufeff# warm\ndef f():\n    pass\n".encode(), ".py")
    parse(b"# warm\n", ".md")
    for mode in MODES:
        parse(b"x = f('a')\n", mode)
    confine()
    source, sink = sys.stdin.buffer, sys.stdout.buffer
    while len(header := source.read(HEADER.size)) == HEADER.size:
        suffix_length, length = HEADER.unpack(header)
        suffix = source.read(suffix_length).decode("ascii", "replace")
        raw = source.read(length)
        usage = resource.getrusage(resource.RUSAGE_SELF)
        _, hard = resource.getrlimit(resource.RLIMIT_CPU)
        resource.setrlimit(resource.RLIMIT_CPU, (int(usage.ru_utime + usage.ru_stime) + CPU_SECONDS_PER_FILE, hard))
        reply = json.dumps(parse(raw, suffix), ensure_ascii=False, separators=(",", ":")).encode()
        sink.write(REPLY.pack(len(reply)) + reply)
        sink.flush()


if __name__ == "__main__":
    main()
