"""Monorepo-aware ranker. Prefers canonical symbols/docs and multi-term coverage over snapshots."""
import re

STOP_WORDS = {
    "a", "an", "do", "how", "the", "is", "what", "when", "my", "to", "for",
    "in", "of", "and", "can", "i", "which", "are", "with", "on", "this",
    "does", "where", "happens",
}

SNAPSHOT_PARTS = {
    "agentnexus-evidence", "agentnexus-routing-build", "agentnexus-sx-upgrade",
    "mark2test", "mark 2", "sxmark2", "implementing", "implimeting",
    "scratch", "claude outputs", "default-workspace", "baseline-files",
    "five-whys",
}

CODE_INTENT_WORDS = {
    "code", "def", "class", "function", "method", "arguments", "built",
    "worktree", "commit", "checks",
}


def score(query, section, relevance):
    q_low = query.casefold().strip()
    all_terms = set(re.findall(r"\w+", q_low))
    content_terms = {t for t in all_terms if t not in STOP_WORDS} or all_terms

    title_low = section["title"].casefold()
    title_terms = set(re.findall(r"\w+", title_low))
    symbol_low = section["symbol"].casefold()
    symbol_terms = set(re.findall(r"\w+", symbol_low))
    path_low = section["path"].casefold()
    path_parts = path_low.split("/")
    path_terms = set(re.findall(r"\w+", path_low))
    haystack = f"{title_low} {symbol_low} {path_low} {section['body'].casefold()}"

    exact = bool(q_low) and q_low in {symbol_low, symbol_low.split(".")[-1], title_low}
    dotted_hits = sum(
        1 for tok in re.findall(r"[A-Za-z_]\w*\.[A-Za-z_]\w*", query)
        if tok.casefold() == symbol_low
    )
    coverage = sum(1 for t in content_terms if t in haystack)
    sym_hits = len({t for t in content_terms if len(t) >= 3} & symbol_terms)
    sym_weight = 16.0 if (len(content_terms) <= 2 or coverage >= 2) else 6.0
    title_overlap = len(content_terms & title_terms)
    path_overlap = len(content_terms & path_terms)
    depth_bonus = max(0, 4 - len(path_parts)) * 2.5
    code_bonus = 8.0 if (content_terms & CODE_INTENT_WORDS and symbol_low) else 0.0

    penalty = 0.0
    if any(p in SNAPSHOT_PARTS for p in path_parts):
        penalty += 25.0
    if "docs/research/" in path_low or "/tests/" in f"/{path_low}":
        penalty += 10.0
    # Prefer focused methods/sections over giant enclosing class/module spans.
    span_lines = max(1, int(section.get("end", 1)) - int(section.get("start", 1)) + 1)
    if span_lines > 60:
        penalty += min(14.0, (span_lines - 60) * 0.08)

    return (
        1000.0 * exact
        + 450.0 * dotted_hits
        + 12.0 * coverage
        + sym_weight * sym_hits
        + 10.0 * title_overlap
        + 6.0 * path_overlap
        + depth_bonus
        + code_bonus
        - penalty
        + relevance
    )
