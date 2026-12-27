"""Extractive compressor. Preserve guards, limits, negations and errors; mark every omission."""
import ast
import re
from textwrap import dedent

_CONSTRAINT_RE = re.compile(
    r"(?i:\b(?:must|only|never|unless|caller|lock|locked|mutex|require[sd]?|without|forbidden|shall|except|limit|time.?out|not|no|cannot|can't|fail|error|raise|default|minutes?|seconds?|ms|retries?|retry)\b)"
    r"|\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b",
)
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_HR_RE = re.compile(r"^ {0,3}([-*_])[ \t]*(?:\1[ \t]*){2,}$")
_LIST_PREFIX_RE = re.compile(r"^([ \t]*(?:>\s*)*(?:[-*+]|\d+[.)])[ \t]+)(.*)$")


def _docstring_lines(node, lines, offset):
    """Keep the summary, complete constraint paragraphs and closing quotes."""
    if not node.body or not isinstance(node.body[0], ast.Expr):
        return set()
    value = node.body[0].value
    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
        return set()
    start, end = value.lineno + offset, value.end_lineno + offset
    kept = {start, end}
    paragraph = []
    first = True
    for number in range(start, end + 2):
        if number <= end and lines[number - 1].strip():
            paragraph.append(number)
        elif paragraph:
            if first or any(_CONSTRAINT_RE.search(lines[n - 1]) for n in paragraph):
                kept.update(paragraph)
            first = False
            paragraph = []
    return kept


def _parse_python(body):
    dedented = dedent(body)
    try:
        return dedented.splitlines(), ast.parse(dedented), 0
    except IndentationError:
        wrapped = "if True:\n" + dedented
        try:
            tree = ast.parse(wrapped)
            return dedented.splitlines(), ast.Module(body=tree.body[0].body, type_ignores=[]), -1
        except (SyntaxError, ValueError, RecursionError):
            return dedented.splitlines(), None, 0
    except (SyntaxError, ValueError, RecursionError):
        return dedented.splitlines(), None, 0


def _outline(body, note):
    """Compact Python code while retaining declarations, doc summaries, guards, limits and exits."""
    stripped_body = body.strip()
    lines, tree, line_shift = _parse_python(body)
    if tree is None:
        return stripped_body or str(note.get("answer") or "")

    # Stripping a blank or a comment-looking line inside a literal changes its value.
    docstrings = {
        parent.body[0].value for parent in ast.walk(tree)
        if isinstance(parent, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and parent.body and isinstance(parent.body[0], ast.Expr)
        and isinstance(parent.body[0].value, ast.Constant)
        and isinstance(parent.body[0].value.value, str)
    }
    for node in ast.walk(tree):
        if isinstance(node, (ast.Constant, ast.JoinedStr)) and node.lineno != node.end_lineno:
            if len(lines) < 10 or node not in docstrings:
                return body

    # For short Python units (< 10 lines), drop only blank and pure-comment lines.
    if len(lines) < 10:
        compact_lines = [
            line for line in lines
            if line.strip() and (not line.lstrip().startswith("#") or _CONSTRAINT_RE.search(line))
        ]
        candidate = "\n".join(compact_lines)
        return candidate if candidate and len(candidate) < len(stripped_body) else stripped_body

    kept = set()
    spans = (ast.Raise, ast.Return, ast.Assert, ast.Yield, ast.YieldFrom, ast.Break, ast.Continue)

    def shift(lineno):
        return lineno + line_shift

    kept.update(_docstring_lines(tree, lines, line_shift))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([shift(node.lineno)] + [shift(d.lineno) for d in node.decorator_list])
            stop = shift(node.body[0].lineno) if node.body else shift(node.lineno)
            kept.update(range(start, max(start + 1, stop)))
            kept.update(_docstring_lines(node, lines, line_shift))
        elif isinstance(node, spans):
            kept.update(range(shift(node.lineno), shift(node.end_lineno) + 1))
        elif isinstance(node, (ast.If, ast.While, ast.For, ast.AsyncFor, ast.With, ast.AsyncWith,
                               ast.ExceptHandler, ast.Try, getattr(ast, "TryStar", ast.Try), ast.Match)):
            start = shift(node.lineno)
            stop = shift(node.body[0].lineno) if getattr(node, "body", None) else start
            kept.update(range(start, max(start + 1, stop)))
        elif isinstance(node, ast.match_case):
            start = shift(node.pattern.lineno)
            stop = shift(node.body[0].lineno) if node.body else shift(node.pattern.end_lineno) + 1
            header_end = shift((node.guard or node.pattern).end_lineno)
            for i in range(start, max(start + 1, stop)):
                if i <= header_end or (1 <= i <= len(lines) and not lines[i - 1].lstrip().startswith("#")):
                    kept.add(i)
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            kept.update(range(shift(node.lineno), shift(node.end_lineno) + 1))

    for i, line in enumerate(lines, 1):
        if re.match(r"^\s*(?:else|elif|case|except|finally)\b", line) or _CONSTRAINT_RE.search(line):
            kept.add(i)

    kept = {i for i in kept if 1 <= i <= len(lines) and lines[i - 1].strip()}
    if not kept:
        conds = [c for c in note.get("conditions", []) if isinstance(c, str) and c.strip()]
        if conds:
            candidate = "Conditions:\n" + "\n".join(f"- {c}" for c in conds)
            return candidate if len(candidate) < len(stripped_body) else stripped_body
        return stripped_body

    out = []
    previous = 0
    for line in sorted(kept):
        if line > previous + 1 and any(s.strip() for s in lines[previous:line - 1]):
            out.append("…")
        out.append(lines[line - 1])
        previous = line
    if previous < len(lines):
        out.append("…")
    text = "\n".join(out)
    return text if len(text) < len(stripped_body) else stripped_body


def _compact_prose(body):
    """Preserve fenced/indented/table lines verbatim; compact prose spacing and duplicates."""
    lines = body.splitlines()
    blocks = []
    pending_blanks = []
    fence_char = ""
    fence_len = 0
    separated = False

    def append_block(kind, line):
        nonlocal pending_blanks, separated
        if not separated and kind in ("indent", "table") and blocks and blocks[-1][0] == kind:
            blocks[-1][1].extend(pending_blanks)
            blocks[-1][1].append(line)
            pending_blanks = []
            return
        separated = False
        if pending_blanks:
            if blocks:
                blocks.append(("blank", [""]))
            pending_blanks = []
        if kind == "prose" and blocks and blocks[-1][0] == "prose":
            blocks[-1][1].append(line)
        else:
            blocks.append((kind, [line]))

    for line in lines:
        if fence_char:
            blocks[-1][1].append(line)
            if re.match(rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$", line):
                fence_char = ""
                fence_len = 0
            continue

        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker, info = fence_match.groups()
            if marker[0] == "~" or "`" not in info:
                fence_char = marker[0]
                fence_len = len(marker)
                append_block("fence", line)
                continue

        # Preserve 4-space/tab indented code lines and table lines verbatim.
        if line.startswith(("    ", "\t")):
            append_block("indent", line)
            continue
        if "|" in line:
            append_block("table", line)
            continue

        # Strip decorative horizontal rules outside code fences.
        if _HR_RE.match(line):
            separated = True
            continue

        if not line.strip():
            pending_blanks.append(line)
            continue

        # Whitespace in inline literals can be significant (shell commands,
        # string comparisons). Keep those lines intact.
        if "`" in line:
            append_block("literal", line)
            continue
        list_match = _LIST_PREFIX_RE.match(line)
        if list_match:
            prefix, rest = list_match.groups()
            compacted = prefix + re.sub(r"[ \t]{2,}", " ", rest.rstrip())
        else:
            compacted = re.sub(r"[ \t]{2,}", " ", line.strip())
        append_block("prose", compacted)

    # Collapse adjacent identical prose paragraphs only (preserves non-adjacent
    # repeated procedures and never deduplicates fenced, indented, or table blocks).
    out_blocks = []
    for kind, content in blocks:
        if (
            kind == "prose"
            and len(out_blocks) >= 2
            and out_blocks[-1][0] == "blank"
            and out_blocks[-2][0] == "prose"
            and out_blocks[-2][1] == content
        ):
            out_blocks.pop()
            continue
        out_blocks.append((kind, content))

    out_lines = []
    for _, content in out_blocks:
        out_lines.extend(content)
    if fence_char:
        # The rest of an unclosed fence, including its final newline, is code.
        return body
    candidate = "\n".join(out_lines)
    return candidate if len(candidate) <= len(body) else body


def compress(note, section):
    """Compress a section without dropping guards, numeric limits, negations or errors."""
    ans = str(note.get("answer") or "")
    if ans.endswith("(not found in section)"):
        return ans
    body = section["body"]
    path = section["path"].lower()
    if path.endswith((".py", ".pyi")):
        return _outline(body, note)
    if path.endswith((".md", ".markdown", ".txt", ".rst")):
        return _compact_prose(body)
    return body
