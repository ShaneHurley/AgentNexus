"""Pure source text extraction into line-bounded units."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from bisect import bisect_left
from pathlib import PurePosixPath

_LINE_SPLIT_RE = re.compile(r"\r\n|\r|\n")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_ATX_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_TRAILING_HASHES_RE = re.compile(r"[ \t]+#+$")
_SETEXT_UNDERLINE_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_NON_SETEXT_PREFIX_RE = re.compile(
    r"^(?: {4}|\t| {0,3}(?:>|[-*+][ \t]|\d+[.)][ \t]|(?:\*[ \t]*){3,}$|(?:-[ \t]*){3,}$|(?:_[ \t]*){3,}$))"
)

_PYTHON_EXTS = {".py", ".pyi", ".pyw"}
_MARKDOWN_EXTS = {".md", ".markdown", ".mdown", ".mkd"}


def _split_lines(text: str) -> list[str]:
    if not text:
        return []
    lines = _LINE_SPLIT_RE.split(text)
    if text.endswith(("\n", "\r")):
        lines.pop()
    return lines


def _label_for_path(path: str) -> str:
    p = PurePosixPath(path.replace("\\", "/"))
    return p.stem or p.name or "text"


def _make_unit(lines: list[str], start: int, end: int, title: str, symbol: str = "") -> dict:
    return {
        "title": title,
        "symbol": symbol,
        "start": start,
        "end": end,
        "body": "\n".join(lines[start - 1 : end]),
    }


def _trimmed_bounds(lines: list[str], start: int, end: int) -> tuple[int, int] | None:
    while start <= end and not lines[start - 1].strip():
        start += 1
    while end >= start and not lines[end - 1].strip():
        end -= 1
    if start > end:
        return None
    return start, end


def _decorator_start_lines(lines: list[str]) -> list[int]:
    at_lines: list[int] = []
    paren_level = 0
    stmt_start = True
    try:
        tokens = tokenize.generate_tokens(io.StringIO("\n".join(lines)).readline)
        for tok in tokens:
            tok_type = tok.type
            if tok_type in (tokenize.ENCODING, tokenize.COMMENT, tokenize.NL):
                continue
            if tok_type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
                stmt_start = True
                continue
            if tok_type == tokenize.OP:
                if tok.string == "@" and paren_level == 0 and stmt_start:
                    at_lines.append(tok.start[0])
                elif tok.string in ("(", "[", "{"):
                    paren_level += 1
                elif tok.string in (")", "]", "}"):
                    paren_level = max(0, paren_level - 1)
            stmt_start = False
    except (tokenize.TokenError, IndentationError):
        return []
    return at_lines


def _node_span(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    at_lines: list[int] | None = None,
) -> tuple[int, int]:
    start = node.lineno
    if node.decorator_list:
        start = min(start, *(d.lineno for d in node.decorator_list))
        if at_lines:
            idx = bisect_left(at_lines, node.lineno)
            count = len(node.decorator_list)
            if idx >= count:
                start = min(start, at_lines[idx - count])
    end = node.end_lineno if node.end_lineno is not None else node.lineno
    return start, end


def _dedupe(units: list[dict]) -> list[dict]:
    seen: set[tuple[int, int]] = set()
    result: list[dict] = []
    for unit in units:
        span = (unit["start"], unit["end"])
        if span not in seen:
            seen.add(span)
            result.append(unit)
    return result


def _extract_plain(lines: list[str], label: str) -> list[dict]:
    bounds = _trimmed_bounds(lines, 1, len(lines))
    if bounds is None:
        return []
    start, end = bounds
    return [_make_unit(lines, start, end, label)]


def _definitions(scope):
    """Find declarations even under conditionals, stopping at each new scope."""
    for child in ast.iter_child_nodes(scope):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield child
        elif isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
            yield from _definitions(child)


def _collect_class_units(
    lines: list[str],
    node: ast.ClassDef,
    prefix: str,
    out: list[dict],
    at_lines: list[int],
) -> None:
    qual = f"{prefix}.{node.name}" if prefix else node.name
    start, end = _node_span(node, at_lines)
    out.append(_make_unit(lines, start, end, qual, qual))
    for child in _definitions(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            m_qual = f"{qual}.{child.name}"
            m_start, m_end = _node_span(child, at_lines)
            out.append(_make_unit(lines, m_start, m_end, m_qual, m_qual))
        elif isinstance(child, ast.ClassDef):
            _collect_class_units(lines, child, qual, out, at_lines)


def _extract_python(lines: list[str], text: str, label: str) -> list[dict]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return _extract_plain(lines, label)

    top_defs = [
        node
        for node in _definitions(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    if not top_defs:
        return _extract_plain(lines, "module")

    at_lines = _decorator_start_lines(lines)
    top_defs.sort(key=lambda node: _node_span(node, at_lines))
    units: list[dict] = []
    cursor = 1
    first = True

    for node in top_defs:
        start, end = _node_span(node, at_lines)
        if cursor < start:
            gap = _trimmed_bounds(lines, cursor, start - 1)
            if gap is not None:
                title = "module" if first else f"{label} lines {gap[0]}-{gap[1]}"
                units.append(_make_unit(lines, gap[0], gap[1], title))
        first = False

        if isinstance(node, ast.ClassDef):
            _collect_class_units(lines, node, "", units, at_lines)
        else:
            units.append(_make_unit(lines, start, end, node.name, node.name))

        cursor = max(cursor, end + 1)

    if cursor <= len(lines):
        gap = _trimmed_bounds(lines, cursor, len(lines))
        if gap is not None:
            units.append(_make_unit(lines, gap[0], gap[1], f"{label} lines {gap[0]}-{gap[1]}"))

    return _dedupe(units)


def _extract_markdown(lines: list[str], label: str) -> list[dict]:
    headings: list[tuple[int, str]] = []
    fence_char = ""
    fence_len = 0
    para_start: int | None = None
    para_lines: list[str] = []

    for lineno, line in enumerate(lines, start=1):
        if fence_char:
            close_re = re.compile(rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$")
            if close_re.match(line):
                fence_char = ""
                fence_len = 0
            continue

        fence_match = _FENCE_OPEN_RE.match(re.sub(r"^ {0,3}(?:[-+*]|\d+[.)])[ \t]+", "", line))
        if fence_match:
            marker, info = fence_match.groups()
            if marker[0] == "~" or "`" not in info:
                fence_char = marker[0]
                fence_len = len(marker)
                para_start = None
                para_lines.clear()
                continue

        heading_match = _ATX_HEADING_RE.match(line)
        if heading_match:
            raw_title = (heading_match.group(2) or "").strip()
            title = _TRAILING_HASHES_RE.sub("", raw_title).strip()
            if title and set(title) == {"#"} and not _TRAILING_HASHES_RE.search(raw_title):
                title = ""
            headings.append((lineno, title or "section"))
            para_start = None
            para_lines.clear()
            continue

        if para_start is not None and _SETEXT_UNDERLINE_RE.match(line):
            title = " ".join(para_lines).strip()
            headings.append((para_start, title or "section"))
            para_start = None
            para_lines.clear()
            continue

        if not line.strip() or _NON_SETEXT_PREFIX_RE.match(line) or _SETEXT_UNDERLINE_RE.match(line):
            para_start = None
            para_lines.clear()
            continue

        if para_start is None:
            para_start = lineno
        para_lines.append(line.strip())

    if not headings:
        return _extract_plain(lines, label)

    units: list[dict] = []
    first_heading_line = headings[0][0]
    if first_heading_line > 1:
        preamble = _trimmed_bounds(lines, 1, first_heading_line - 1)
        if preamble is not None:
            units.append(_make_unit(lines, preamble[0], preamble[1], "preamble"))

    for idx, (start, title) in enumerate(headings):
        raw_end = headings[idx + 1][0] - 1 if idx + 1 < len(headings) else len(lines)
        end = raw_end
        while end > start and not lines[end - 1].strip():
            end -= 1
        units.append(_make_unit(lines, start, end, title))

    return _dedupe(units)


def extract(path: str, text: str) -> list[dict]:
    """Extract line-bounded units from source text without performing I/O."""
    lines = _split_lines(text)
    if not lines:
        return []

    label = _label_for_path(path)
    ext = PurePosixPath(path.replace("\\", "/")).suffix.lower()

    if ext in _PYTHON_EXTS:
        return _extract_python(lines, text, label)
    if ext in _MARKDOWN_EXTS:
        return _extract_markdown(lines, label)
    return _extract_plain(lines, label)
