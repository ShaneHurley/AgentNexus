"""Pure extractive AI reference builder for code, Markdown, and text sections."""

from __future__ import annotations

import ast
import hashlib
import io
import re
import textwrap
import tokenize
from pathlib import Path

_PY_EXTS = {".py", ".pyi"}
_MD_EXTS = {".md", ".markdown", ".mdx", ".mdown", ".mkd"}

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_MD_REF_DEF_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(<[^>]+>|\S+)", re.MULTILINE)
_PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+(\.*\w*(?:\.\w+)*)\s+import\s+(.+)|import\s+(.+))")
_PY_SIG_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+\w+.*")
_PY_GUARD_RE = re.compile(r"^\s*(?:if\b|elif\b|except\b|raise\b|assert\b)")
_MD_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_MD_LIST_PREFIX_RE = re.compile(r"^\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")

_CONSTRAINT_RE = re.compile(
    r"(?:"
    r"\b(?:must|mustn't|shall|should|shouldn't|required|requires|require|mandatory|"
    r"only|unless|except|exceptions?|otherwise|provided|limit|limits|limited|"
    r"max|min|maximum|minimum|at\s+least|at\s+most|no\s+more\s+than|no\s+less\s+than|"
    r"up\s+to|exceed|exceeds|below|above|under|over|timeout|retry|retries|"
    r"deprecated|warning|caution|important|forbidden|prohibited|disallow|disallowed|"
    r"deny|denied|prevent|prevents|avoid|invalid|without|never|none|cannot|can't|"
    r"won't|don't|doesn't|didn't|isn't|aren't|wasn't|weren't|not|no|"
    r"error|errors|fail|fails|failure|raise|raises|raised|when|if)\b"
    r"|\b\d+(?:\.\d+)?\s*(?:ms|s|sec|secs|seconds?|min|mins|minutes?|h|hr|hrs|hours?|"
    r"d|days?|b|kb|mb|gb|tb|kib|mib|gib|tib|bytes?|bits?|hz|khz|mhz|ghz|"
    r"req/s|rps|rpm|qps|%|px|em|rem|pt|mm|cm|m|km|kg|g|mg|lb|lbs|oz|v|mv|a|ma|w|kw)\b"
    r"|(?:<=|>=|!=|==)\s*\S+"
    r")",
    re.IGNORECASE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'`(\[])")


def propose(section: dict) -> dict:
    """Return a pure extractive AI reference dict for a section.

    Input keys: path, title, symbol (optional/empty), body, start, end (1-based).
    Output keys: key, aliases, answer, conditions, references.
    """
    path = str(section.get("path") or "")
    title = str(section.get("title") or "").strip()
    symbol = str(section.get("symbol") or "").strip()
    body = str(section.get("body") or "")

    key = _make_key(path, symbol, title)
    aliases = _make_aliases(path, symbol, title)

    ext = Path(path).suffix.lower()
    if ext in _PY_EXTS:
        answer, conditions, references = _extract_python(body, symbol, title)
    elif ext in _MD_EXTS:
        answer, conditions, references = _extract_markdown(body, symbol, title)
    else:
        answer, conditions, references = _extract_text(body, symbol, title)

    return {
        "key": key,
        "aliases": aliases,
        "answer": answer,
        "conditions": conditions,
        "references": references,
    }


def _slug(value: str) -> str:
    return _SLUG_RE.sub("-", value.lower()).strip("-")


def _make_key(path: str, symbol: str, title: str) -> str:
    scope = symbol or title or "section"
    digest = hashlib.sha256(f"{path}\0{scope}".encode("utf-8")).hexdigest()[:8]
    path_slug = _slug(path) or "file"
    scope_slug = _slug(scope) or "section"
    return f"{path_slug}--{scope_slug}-{digest}"


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        s = item.strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _make_aliases(path: str, symbol: str, title: str) -> list[str]:
    aliases: list[str] = []
    if symbol:
        aliases.append(symbol)
        if "." in symbol:
            short = symbol.rsplit(".", 1)[-1]
            if short:
                aliases.append(short)
        if symbol.lower() != symbol:
            aliases.append(symbol.lower())
        spaced = symbol.replace(".", " ").replace("_", " ").strip()
        if spaced and spaced != symbol:
            aliases.append(spaced)
        if path:
            aliases.append(f"{path}:{symbol}")
    if title:
        aliases.append(title)
        if title.lower() != title:
            aliases.append(title.lower())
    return _dedupe(aliases)


# ---------------------------------------------------------------------------
# Python AST extraction
# ---------------------------------------------------------------------------


def _extract_python(body: str, symbol: str, title: str) -> tuple[str, list[str], list[str]]:
    if not body.strip():
        return (symbol or title), [], []

    source, tree = _parse_python(body)
    if tree is None:
        return _extract_python_fallback(body, symbol, title)

    references = _collect_py_imports(tree)
    target = _find_target_node(tree, symbol)
    conditions: list[str] = []
    answer_parts: list[str] = []

    if target is not None:
        for base in getattr(target, "bases", ()):
            base_str = _seg(source, base)
            if base_str and base_str != "object":
                references.append(base_str)

        header = _extract_header(source, target)
        if symbol and symbol not in header:
            answer_parts.append(f"{symbol}: {header}")
        else:
            answer_parts.append(header)

        doc = ast.get_docstring(target, clean=True)
        if doc:
            answer_parts.append(doc)
            conditions.extend(_extract_prose_conditions(doc))

        body_source = _extract_body_source(source, target)
        if body_source:
            answer_parts.append(body_source)

        if isinstance(target, ast.ClassDef):
            _walk_class_body(source, target, conditions)
        else:
            _walk_stmts(source, target.body, [], conditions)

        if conditions:
            answer_parts.append("Conditions:\n" + "\n".join(f"- {c}" for c in _dedupe(conditions)))
    elif symbol:
        return f"{symbol} (not found in section)", [], _dedupe(references)
    else:
        doc = ast.get_docstring(tree, clean=True)
        if title:
            answer_parts.append(title)
        if doc:
            answer_parts.append(doc)
            conditions.extend(_extract_prose_conditions(doc))
        body_source = _extract_body_source(source, tree)
        if body_source:
            answer_parts.append(body_source)
        _walk_stmts(source, tree.body, [], conditions)
        if conditions:
            answer_parts.append("Conditions:\n" + "\n".join(f"- {c}" for c in _dedupe(conditions)))

    return "\n".join(part for part in answer_parts if part), _dedupe(conditions), _dedupe(references)


def _parse_python(body: str) -> tuple[str, ast.Module | None]:
    try:
        return body, ast.parse(body)
    except IndentationError:
        # Wrapping an indented method preserves whitespace inside multiline literals.
        source = "if True:\n" + body
        try:
            return source, ast.Module(body=ast.parse(source).body[0].body, type_ignores=[])
        except SyntaxError:
            pass
    except SyntaxError:
        pass
    return body, None


def _collect_py_imports(tree: ast.Module) -> list[str]:
    refs: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name:
                    refs.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * (node.level or 0)
            module = node.module or ""
            base = f"{prefix}{module}"
            if not node.names:
                if base:
                    refs.append(base)
                continue
            for alias in node.names:
                if alias.name == "*":
                    if base:
                        refs.append(f"{base}.*" if module else f"{prefix}*")
                elif module:
                    refs.append(f"{base}.{alias.name}")
                else:
                    refs.append(f"{prefix}{alias.name}")
    return refs


def _find_target_node(
    tree: ast.Module, symbol: str
) -> ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None:
    def_types = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    if not symbol:
        return None

    qualified_match = None
    suffix_match = None
    top_level_short = None
    nested_short_matches: list[ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef] = []
    short = symbol.rsplit(".", 1)[-1]
    is_qualified = "." in symbol
    has_top_level_class = any(isinstance(s, ast.ClassDef) for s in tree.body)

    def _visit(stmts: list[ast.stmt], prefix: str) -> None:
        nonlocal qualified_match, suffix_match, top_level_short
        for stmt in stmts:
            if not isinstance(stmt, def_types):
                _visit([c for c in ast.iter_child_nodes(stmt)
                        if isinstance(c,(ast.stmt,ast.ExceptHandler,ast.match_case))],prefix)
                continue
            qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
            if qname == symbol and qualified_match is None:
                qualified_match = stmt
            if is_qualified and symbol.endswith(f".{qname}") and suffix_match is None:
                if prefix or not has_top_level_class:
                    suffix_match = stmt
            if not is_qualified and stmt.name == short:
                if not prefix and top_level_short is None:
                    top_level_short = stmt
                elif prefix:
                    nested_short_matches.append(stmt)
            _visit(stmt.body, qname)

    _visit(tree.body, "")
    if qualified_match is not None:
        return qualified_match
    if is_qualified:
        return suffix_match
    if top_level_short is not None:
        return top_level_short
    if len(nested_short_matches) == 1:
        return nested_short_matches[0]
    return None


def _seg(source: str, node: ast.AST) -> str:
    raw = ast.get_source_segment(source, node)
    if raw is None:
        raw = ast.unparse(node)
    return _collapse_multiline(raw)


def _line_offsets(text: str) -> list[int]:
    offsets = [0]
    for line in text.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _collapse_multiline(text: str) -> str:
    stripped = text.strip()
    if "\n" not in stripped:
        return stripped
    offsets = _line_offsets(stripped)
    replacements: list[tuple[int, int, str]] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(stripped).readline))
    except tokenize.TokenError:
        return stripped
    if any(tok.type == tokenize.COMMENT for tok in tokens):
        return stripped

    for idx, tok in enumerate(tokens):
        if tok.type not in (tokenize.NL, tokenize.NEWLINE):
            continue
        start = offsets[tok.start[0] - 1] + tok.start[1]
        end = offsets[tok.end[0] - 1] + tok.end[1]
        while start > 0 and stripped[start - 1] in " \t":
            start -= 1
        while end < len(stripped) and stripped[end] in " \t":
            end += 1
        prev_str = tokens[idx - 1].string if idx > 0 else ""
        next_str = tokens[idx + 1].string if idx + 1 < len(tokens) else ""
        # Avoid introducing spaces just inside delimiters.
        if prev_str in ("(", "[", "{") or next_str in (")", "]", "}", ""):
            rep = ""
        else:
            rep = " "
        replacements.append((start, end, rep))

    if not replacements:
        return stripped
    out: list[str] = []
    cursor = 0
    for start, end, rep in replacements:
        if start < cursor:
            continue
        out.append(stripped[cursor:start])
        out.append(rep)
        cursor = end
    out.append(stripped[cursor:])
    return "".join(out).strip()


def _extract_header(
    source: str, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
) -> str:
    lines = source.splitlines()
    decorators = [f"@{_seg(source, dec)}" for dec in node.decorator_list]
    start_idx = node.lineno - 1
    end_idx = node.body[0].lineno - 1 if node.body else len(lines)
    header_chunk = "\n".join(lines[start_idx : max(start_idx + 1, end_idx + 1)])

    # Match the declaration's indentation without changing quoted lines.
    if node.col_offset:
        prefix = lines[start_idx][:node.col_offset]
        protected = {i for part in ast.walk(node) if isinstance(part,ast.Constant)
                     and isinstance(part.value,(str,bytes))
                     for i in range(part.lineno+1,part.end_lineno+1)}
        header_chunk = "\n".join(line if i in protected else line.removeprefix(prefix)
                                  for i,line in enumerate(header_chunk.splitlines(),node.lineno))
    sig = _slice_signature_header(header_chunk)
    if not sig:
        sig = _unparse_header(node)

    return "\n".join([*decorators, sig]) if decorators else sig


def _slice_signature_header(chunk: str) -> str:
    """Extract the exact def/class header through its terminating colon."""
    paren = bracket = brace = 0
    lambda_depth = 0
    offsets = _line_offsets(chunk)
    try:
        tokens = tokenize.generate_tokens(io.StringIO(chunk).readline)
        for tok in tokens:
            tok_type, tok_str, _start, end, _line = tok
            if tok_type == tokenize.OP:
                if tok_str == "(":
                    paren += 1
                elif tok_str == ")":
                    paren -= 1
                elif tok_str == "[":
                    bracket += 1
                elif tok_str == "]":
                    bracket -= 1
                elif tok_str == "{":
                    brace += 1
                elif tok_str == "}":
                    brace -= 1
                elif tok_str == ":" and paren == 0 and bracket == 0 and brace == 0:
                    if lambda_depth > 0:
                        lambda_depth -= 1
                    else:
                        end_offset = offsets[end[0] - 1] + end[1]
                        return chunk[:end_offset].strip()
            elif (
                tok_type == tokenize.NAME
                and tok_str == "lambda"
                and paren == 0
                and bracket == 0
                and brace == 0
            ):
                lambda_depth += 1
    except tokenize.TokenError:
        return ""
    return ""


def _unparse_header(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> str:
    type_params = getattr(node, "type_params", ())
    tp_part = f"[{', '.join(ast.unparse(tp) for tp in type_params)}]" if type_params else ""
    if isinstance(node, ast.ClassDef):
        bases = [
            *(ast.unparse(b) for b in node.bases),
            *(
                f"{kw.arg}={ast.unparse(kw.value)}" if kw.arg else f"**{ast.unparse(kw.value)}"
                for kw in node.keywords
            ),
        ]
        bases_part = f"({', '.join(bases)})" if bases else ""
        return f"class {node.name}{tp_part}{bases_part}:"
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    args = ast.unparse(node.args)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"{prefix} {node.name}{tp_part}({args}){ret}:"


def _extract_body_source(
    source: str, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Module
) -> str:
    body = node.body
    if not body:
        return ""
    start_idx = 0
    if (
        isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        start_idx = 1
    stmts = body[start_idx:]
    if not stmts:
        return ""

    node_lineno = getattr(node, "lineno", 0)
    if node_lineno and stmts[0].lineno == node_lineno:
        parts: list[str] = []
        for s in stmts:
            seg = ast.get_source_segment(source, s)
            parts.append(seg if seg is not None else ast.unparse(s))
        return "\n".join(parts)

    lines = source.splitlines()
    first = stmts[0]
    first_line = min([first.lineno, *(d.lineno for d in getattr(first, "decorator_list", ()))])
    last_line = max((s.end_lineno or s.lineno) for s in stmts)
    chunk = "\n".join(lines[first_line - 1 : last_line])
    return chunk.strip("\n")


def _join_guards(guards: list[str]) -> str:
    return ("; ".join(guards) + ": ") if guards else ""


def _is_guard_body(stmts: list[ast.stmt]) -> bool:
    if not stmts or len(stmts) > 2:
        return False
    return any(isinstance(s, (ast.Return, ast.Continue, ast.Break)) for s in stmts)


def _inline_body(source: str, stmts: list[ast.stmt]) -> str:
    return "; ".join(_seg(source, s) for s in stmts)


def _walk_class_body(source: str, cls: ast.ClassDef, conditions: list[str]) -> None:
    for stmt in cls.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = ast.get_docstring(stmt, clean=True)
            if doc:
                for c in _extract_prose_conditions(doc):
                    conditions.append(f"{stmt.name}: {c}")
            _walk_stmts(source, stmt.body, [stmt.name], conditions)
        elif isinstance(stmt, ast.ClassDef):
            _walk_class_body(source, stmt, conditions)
        else:
            _walk_stmts(source, [stmt], [], conditions)


def _negate(expr: str) -> str:
    try:
        node = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return f"not ({expr})"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        inner = ast.get_source_segment(expr, node.operand)
        return inner.strip() if inner is not None else ast.unparse(node.operand)
    if isinstance(node, (ast.Name, ast.Attribute, ast.Call, ast.Subscript, ast.Constant)):
        return f"not {expr}"
    return f"not ({expr})"


def _paren_if_compound(expr: str) -> str:
    try:
        node = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return f"({expr})"
    if isinstance(node, (ast.BoolOp, ast.NamedExpr, ast.IfExp, ast.Lambda)):
        return f"({expr})"
    return expr


def _is_irrefutable_pattern(pattern: ast.pattern) -> bool:
    if isinstance(pattern, ast.MatchAs):
        return pattern.pattern is None or _is_irrefutable_pattern(pattern.pattern)
    if isinstance(pattern, ast.MatchOr):
        return any(_is_irrefutable_pattern(p) for p in pattern.patterns)
    return False


def _stmt_always_exits(stmt: ast.stmt) -> bool:
    if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
        return True
    if isinstance(stmt, ast.If):
        return bool(stmt.orelse) and _always_exits(stmt.body) and _always_exits(stmt.orelse)
    if isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
        if stmt.finalbody and _always_exits(stmt.finalbody):
            return True
        body_exits = _always_exits(stmt.body) or _always_exits(stmt.orelse)
        return body_exits and all(_always_exits(h.body) for h in stmt.handlers)
    if isinstance(stmt, ast.Match):
        has_catchall = any(
            case.guard is None and _is_irrefutable_pattern(case.pattern) for case in stmt.cases
        )
        return has_catchall and all(_always_exits(case.body) for case in stmt.cases)
    # A context manager may suppress a raised exception.
    return False


def _always_exits(stmts: list[ast.stmt]) -> bool:
    return any(_stmt_always_exits(stmt) for stmt in stmts)


def _walk_stmts(
    source: str,
    stmts: list[ast.stmt],
    guards: list[str],
    conditions: list[str],
    in_flow_guard: bool = False,
) -> None:
    cur_guards = list(guards)
    flow_guarded = in_flow_guard
    for stmt in stmts:
        if isinstance(stmt, ast.Raise):
            conditions.append(f"{_join_guards(cur_guards)}{_seg(source, stmt)}")
        elif isinstance(stmt, ast.Assert):
            conditions.append(f"{_join_guards(cur_guards)}{_seg(source, stmt)}")
        elif isinstance(stmt, ast.Return) and flow_guarded:
            conditions.append(f"{_join_guards(cur_guards)}{_seg(source, stmt)}")
        elif isinstance(stmt, ast.If):
            extra = _walk_if(source, stmt, cur_guards, conditions)
            if _stmt_always_exits(stmt):
                break
            if extra:
                cur_guards.extend(extra)
                flow_guarded = True
        elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            _walk_stmts(source, stmt.body, cur_guards, conditions, in_flow_guard=flow_guarded)
            for handler in stmt.handlers:
                exc = _seg(source, handler.type) if handler.type is not None else ""
                label = f"except {exc}" if exc else "except"
                before = len(conditions)
                _walk_stmts(source, handler.body, [*cur_guards, label], conditions)
                if len(conditions) == before:
                    if _is_guard_body(handler.body):
                        conditions.append(
                            f"{_join_guards(cur_guards)}{label}: {_inline_body(source, handler.body)}"
                        )
                    else:
                        conditions.append(f"{_join_guards(cur_guards)}{label}")
            _walk_stmts(source, stmt.orelse, cur_guards, conditions, in_flow_guard=flow_guarded)
            _walk_stmts(source, stmt.finalbody, cur_guards, conditions, in_flow_guard=flow_guarded)
            if _stmt_always_exits(stmt):
                break
        elif isinstance(stmt, ast.While):
            cond = _seg(source, stmt.test)
            _walk_stmts(source, stmt.body, [*cur_guards, f"while {cond}"], conditions)
            _walk_stmts(source, stmt.orelse, cur_guards, conditions)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            label = f"for {_seg(source, stmt.target)} in {_seg(source, stmt.iter)}"
            _walk_stmts(source, stmt.body, [*cur_guards, label], conditions)
            _walk_stmts(source, stmt.orelse, [*cur_guards, label + " exhausted"], conditions)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            _walk_stmts(source, stmt.body, cur_guards, conditions, in_flow_guard=flow_guarded)
            if _stmt_always_exits(stmt):
                break
        elif isinstance(stmt, ast.Match):
            for case in stmt.cases:
                pat = _seg(source, case.pattern)
                label = f"case {pat}"
                if case.guard is not None:
                    label += f" if {_seg(source, case.guard)}"
                _walk_stmts(source, case.body, [*cur_guards, label], conditions)
            if _stmt_always_exits(stmt):
                break
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _walk_stmts(source, stmt.body, [*cur_guards, f"def {stmt.name}"], conditions)
        elif isinstance(stmt, ast.ClassDef):
            _walk_class_body(source, stmt, conditions)


def _walk_if(
    source: str,
    node: ast.If,
    guards: list[str],
    conditions: list[str],
) -> list[str]:
    """Walk an if/elif/else chain and return guards implied on fallthrough."""
    seen_tests: list[str] = []
    exiting_exprs: list[str] = []
    non_exiting_exprs: list[str] = []
    cur: ast.If | None = node
    first = True
    while cur is not None:
        cond = _seg(source, cur.test)
        branch_label = f"if {cond}" if first else f"elif {cond}"
        before = len(conditions)
        _walk_stmts(source, cur.body, [*guards, branch_label], conditions)
        if len(conditions) == before and _is_guard_body(cur.body):
            conditions.append(
                f"{_join_guards(guards)}{branch_label}: {_inline_body(source, cur.body)}"
            )
        if not seen_tests:
            branch_expr = cond
        else:
            prev_neg = _negate(" or ".join(seen_tests))
            branch_expr = f"{_paren_if_compound(prev_neg)} and {_paren_if_compound(cond)}"
        if _always_exits(cur.body):
            exiting_exprs.append(branch_expr)
        else:
            non_exiting_exprs.append(branch_expr)
        seen_tests.append(cond)
        first = False
        if len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
            cur = cur.orelse[0]
        else:
            else_expr = _negate(" or ".join(seen_tests))
            if cur.orelse:
                neg_label = f"else ({else_expr})"
                before_else = len(conditions)
                _walk_stmts(source, cur.orelse, [*guards, neg_label], conditions)
                if len(conditions) == before_else and _is_guard_body(cur.orelse):
                    conditions.append(
                        f"{_join_guards(guards)}{neg_label}: {_inline_body(source, cur.orelse)}"
                    )
                if _always_exits(cur.orelse):
                    exiting_exprs.append(else_expr)
                else:
                    non_exiting_exprs.append(else_expr)
            else:
                non_exiting_exprs.append(else_expr)
            cur = None

    if not exiting_exprs or not non_exiting_exprs:
        return []
    if len(non_exiting_exprs) == 1:
        return [non_exiting_exprs[0]]
    if len(exiting_exprs) == 1:
        return [_negate(exiting_exprs[0])]
    joined = " or ".join(_paren_if_compound(e) for e in exiting_exprs)
    return [f"not ({joined})"]


def _extract_python_fallback(body: str, symbol: str, title: str) -> tuple[str, list[str], list[str]]:
    references: list[str] = []
    conditions: list[str] = []
    sig_lines: list[str] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _PY_IMPORT_RE.match(raw)
        if m:
            from_mod, from_names, imp_names = m.groups()
            if from_mod:
                for item in from_names.split(","):
                    name = item.strip().split(" as ")[0].strip()
                    if name:
                        references.append(f"{from_mod}.{name}" if not from_mod.endswith(".") else f"{from_mod}{name}")
            elif imp_names:
                for item in imp_names.split(","):
                    name = item.strip().split(" as ")[0].strip()
                    if name:
                        references.append(name)
        elif _PY_SIG_RE.match(raw):
            sig_lines.append(line)
        elif _PY_GUARD_RE.match(raw):
            conditions.append(line)

    parts: list[str] = []
    if sig_lines:
        parts.extend(sig_lines)
        if symbol and all(symbol not in s for s in sig_lines):
            parts.insert(0, symbol)
    elif symbol or title:
        parts.append(symbol or title)
    parts.append(body.strip())
    return "\n".join(p for p in parts if p), _dedupe(conditions), _dedupe(references)


# ---------------------------------------------------------------------------
# Markdown and plain text extraction
# ---------------------------------------------------------------------------


def _extract_markdown(body: str, symbol: str, title: str) -> tuple[str, list[str], list[str]]:
    cleaned = body.strip()
    if not cleaned:
        return (symbol or title), [], []

    references = _extract_markdown_links(cleaned)
    conditions = _extract_prose_conditions(cleaned, is_markdown=True)

    heading = ""
    for line in cleaned.splitlines():
        m = _MD_HEADING_RE.match(line)
        if m:
            heading = m.group(2).strip()
            break

    label = symbol or title
    if label and label not in cleaned and label != heading:
        answer = f"{label}\n{cleaned}"
    else:
        answer = cleaned
    return answer, _dedupe(conditions), _dedupe(references)


def _extract_text(body: str, symbol: str, title: str) -> tuple[str, list[str], list[str]]:
    cleaned = body.strip()
    if not cleaned:
        return (symbol or title), [], []

    references = _extract_markdown_links(cleaned)
    conditions = _extract_prose_conditions(cleaned, is_markdown=False)

    label = symbol or title
    if label and label not in cleaned:
        answer = f"{label}\n{cleaned}"
    else:
        answer = cleaned
    return answer, _dedupe(conditions), _dedupe(references)


def _extract_markdown_links(text: str) -> list[str]:
    refs: list[str] = []
    covered_spans: list[tuple[int, int]] = []
    # Inline [label](dest) and ![alt](dest) supporting balanced parentheses.
    i = 0
    n = len(text)
    while i < n:
        pos = text.find("](", i)
        if pos == -1:
            break
        start = pos + 2
        if start < n and text[start] == "<":
            end = text.find(">", start + 1)
            if end != -1:
                dest = text[start + 1 : end].strip()
                if dest:
                    refs.append(dest)
                covered_spans.append((start, end + 1))
                i = end + 1
                continue
        depth = 1
        j = start
        while j < n and depth > 0:
            ch = text[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "\n":
                depth = -1
                break
            j += 1
        if depth == 0:
            inner = text[start : j - 1].strip()
            dest = inner.split()[0] if inner else ""
            if dest:
                refs.append(dest)
            covered_spans.append((start, j))
            i = j
        else:
            i = start

    # Reference-style definitions: [label]: dest
    for m in _MD_REF_DEF_RE.finditer(text):
        dest = m.group(1).strip()
        if dest.startswith("<") and dest.endswith(">"):
            dest = dest[1:-1].strip()
        if dest:
            refs.append(dest)
        covered_spans.append(m.span(1))

    # Bare URLs not already covered by inline/reference link spans
    existing = set(refs)
    for m in _URL_RE.finditer(text):
        ms, me = m.span()
        if any(ms < ce and me > cs for cs, ce in covered_spans):
            continue
        url = m.group(0).rstrip(".,;:!?)")
        if url and url not in existing:
            refs.append(url)
            existing.add(url)

    return refs


def _extract_prose_conditions(text: str, is_markdown: bool = False) -> list[str]:
    conditions: list[str] = []
    in_fence = False
    for raw in text.splitlines():
        if is_markdown and _FENCE_RE.match(raw):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = raw.strip()
        if not line:
            continue
        if is_markdown and _MD_HEADING_RE.match(raw):
            continue
        if is_markdown and _MD_REF_DEF_RE.match(raw):
            continue

        is_list_or_quote = is_markdown and bool(
            _MD_LIST_PREFIX_RE.match(raw) or raw.lstrip().startswith(">")
        )
        if is_list_or_quote:
            cleaned = _MD_LIST_PREFIX_RE.sub("", raw).strip()
            if cleaned and _CONSTRAINT_RE.search(cleaned):
                conditions.append(cleaned)
            continue

        for sentence in _SENTENCE_SPLIT_RE.split(line):
            s = sentence.strip()
            if s and _CONSTRAINT_RE.search(s):
                conditions.append(s)

    return conditions
