"""Bounded text chunks with exact line and column coordinates."""
import ast
import re

LIMIT = 600
OUTPUT = 20 * 1024**2
# The title must start and end on non-space: a lazy match before trailing space is quadratic.
HEADING = re.compile(r"^(#{1,6})\s+(\S(?:.*\S)?)\s*$")


def spans(body, locator):
    widths = range(0, max(1, len(body) - 80), LIMIT - 80)
    for start in widths:
        quote = body[start:start + LIMIT]
        if quote.strip():
            yield dict(locator, char_start=start, char_end=start + len(quote)), quote, ""


def text_chunks(raw, suffix, *, max_bytes=OUTPUT):
    if len(raw) > min(max_bytes, OUTPUT):
        raise ValueError("output-limit")
    value = raw.decode("utf-8-sig")
    if "\x00" in value:
        raise ValueError("binary-text")
    symbols = {}
    if suffix == ".py" and len(raw) <= 1024**2:
        try:
            symbols = {node.lineno: node.name for node in ast.walk(ast.parse(value))
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        except (SyntaxError, RecursionError, MemoryError):
            pass
    heading = ""
    headings = {}
    pending = []
    first = 1
    size = 0
    lines = re.split(r"\r\n|\r|\n", value)
    endings = iter(re.findall(r"\r\n|\r|\n", value))

    def flush():
        quote = "".join(pending).rstrip("\r\n")
        if quote.strip():
            yield {"kind": "lines", "start": first, "end": first + len(pending) - 1}, quote, heading

    for number, line in enumerate(lines, 1):
        ending = next(endings, "")
        new_heading = HEADING.match(line) if suffix == ".md" else None
        symbol = symbols.get(number)
        if pending and (not line.strip() or new_heading or symbol or size + len(line) + len(ending) > LIMIT):
            yield from flush()
            pending.clear()
            size = 0
        if new_heading:
            depth = len(new_heading[1])
            headings = {key: title for key, title in headings.items() if key < depth}
            headings[depth] = new_heading[2]
            heading = " / ".join(headings.values())[:LIMIT]
        elif symbol:
            heading = symbol
        if not line.strip():
            continue
        if len(line) + len(ending) > LIMIT:
            for offset in range(0, max(1, len(line) - 80), LIMIT - 80):
                quote = line[offset:offset + LIMIT]
                if quote.strip():
                    yield {"kind": "lines", "start": number, "end": number,
                           "start_column": offset, "end_column": offset + len(quote)}, quote, heading
            continue
        if not pending:
            first = number
        pending.append(line + ending)
        size += len(line) + len(ending)
    if pending:
        yield from flush()


def snippet(body, locator, limit=600):
    if len(body) <= limit:
        return body, locator
    quote = body[:limit].rstrip("\r\n")
    position = dict(locator)
    if position["kind"] == "lines":
        lines = re.split(r"\r\n|\r|\n", quote)
        position["end"] = position["start"] + len(lines) - 1
        position["start_column"] = position.get("start_column", 0)
        position["end_column"] = len(lines[-1]) + (position["start_column"] if len(lines) == 1 else 0)
    else:
        position["char_end"] = position["char_start"] + len(quote)
    return quote, position


def safe_text_chunks(raw, suffix, *, policy=None, max_bytes=OUTPUT):
    """Extract bounded text chunks with pre-storage secret/canary redaction."""
    from ..privacy import redact_chunk_text

    out = []
    for loc, quote, heading in text_chunks(raw, suffix, max_bytes=max_bytes):
        clean_quote, clean_heading, _ = redact_chunk_text(
            quote, heading, policy=policy, surface="storage"
        )
        if clean_quote:
            out.append((loc, clean_quote, clean_heading))
    return out
