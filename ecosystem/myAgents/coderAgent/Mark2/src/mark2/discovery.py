"""Bounded repository-based request-to-scope discovery for Mark 2."""
from __future__ import annotations

import ast
import fnmatch
import json
import os
from pathlib import Path
import re
import unicodedata
from typing import Any

from .errors import Mark2Error, require
from .policy import denied, restrictions
from .project import inventory, root_path
from .routing import risk_evidence, RISK_RULES
from .symbols import SymbolCache
from .util import confined, digest

STOP_WORDS = frozenset(
    "a about above after again against all also am an and any are aren't as at be because been "
    "before being below between both but by can cannot can't could couldn't did didn't do does "
    "doesn't doing don't down during each few for from further had hadn't has hasn't have haven't "
    "having he he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll "
    "i'm i've if in into is isn't it it's its itself let's me more most mustn't my myself no nor "
    "not of off on once only or other ought our ours ourselves out over own same shan't she she'd "
    "she'll she's should shouldn't so some such than that that's the their theirs them themselves "
    "then there there's these they they'd they'll they're they've this those through to too under "
    "until up very was wasn't we we'd we'll we're we've were weren't what what's when when's where "
    "where's which while who who's whom why why's with won't would wouldn't you you'd you'll you're "
    "you've fix update add remove change implement modify correct correctly relevant appropriate "
    "necessary code file files".split()
)

TOKEN_PATTERN = re.compile(r"[a-z_][a-z0-9_]{1,63}")

SCAN_MAX_FILES = 4096
SCAN_MAX_BYTES = 32 * 1024 * 1024
HARD_MAX_CANDIDATES = 16


def tokenize_request(text: str) -> set[str]:
    """Extract normalized substantive search tokens from natural-language task text."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    raw_tokens = TOKEN_PATTERN.findall(normalized)
    return {t for t in raw_tokens if t not in STOP_WORDS and len(t) >= 2}


def _parse_py_ast(code_bytes: bytes) -> tuple[list[dict[str, Any]], set[str], set[str]]:
    """Extract symbol definitions, imported modules/names, and test indicators."""
    symbols: list[dict[str, Any]] = []
    imports: set[str] = set()
    test_functions: set[str] = set()

    try:
        source = code_bytes.decode("utf-8")
        tree = ast.parse(source)
    except Exception:
        return symbols, imports, test_functions

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.append({
                "name": node.name,
                "line": node.lineno,
                "kind": type(node).__name__,
            })
            if node.name.startswith("test_") or node.name.endswith("_test"):
                test_functions.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
                # Also add root module name
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module)
                imports.add(node.module.split(".")[0])
            for alias in node.names:
                imports.add(alias.name)

    return symbols, imports, test_functions


def discover_scope(
    store_or_root: Any,
    objective: str,
    criteria: list[str | dict] | None = None,
    *,
    paths_hint: list[str] | None = None,
    exclusions: list[str] | None = None,
    max_files: int = 8,
    max_characters: int = 12000,
    store: Any = None,
) -> dict[str, Any]:
    """Perform bounded, deterministic, read-only scope and repository discovery.

    Leverages AST symbol indexing, module import graphs, and risk rules to propose
    a strictly bounded scope of relevant files, evidence-linked justifications,
    complexity class, and risk classification.
    """
    if isinstance(store_or_root, (str, Path)):
        root = root_path(store_or_root)
    elif hasattr(store_or_root, "root") and not isinstance(store_or_root, Path):
        root = Path(store_or_root.root).resolve()
    else:
        root = root_path(store_or_root)

    criteria_texts = []
    if criteria:
        for c in criteria:
            if isinstance(c, dict):
                criteria_texts.append(c.get("statement", ""))
            elif isinstance(c, str):
                criteria_texts.append(c)

    full_text = objective + " " + " ".join(criteria_texts)
    tokens = tokenize_request(full_text)

    # 1. Enforce project policy before any source reads
    from types import SimpleNamespace
    pol_obj = store if store is not None else SimpleNamespace(root=root)
    policies_file = root / ".mark2/policies.json"
    if policies_file.is_file():
        # restrictions() validates schema and raises Mark2Error("POLICY_INVALID", ...) on malformed policy
        # Do not catch and swallow; malformed policy must block source access
        try:
            pol_data = restrictions(pol_obj)
        except Mark2Error:
            raise
        except Exception as exc:
            raise Mark2Error("POLICY_INVALID", f"Malformed project restrictions; no source access admitted: {exc}")
    else:
        pol_data = {
            "schema": "project-policy/v1",
            "deny_paths": [".git", ".mark2"],
            "allow_local_checks": False,
        }

    user_exclusions = set(exclusions or [])

    # 2. Bounded directory traversal with scan limits and canonical policy filtering before reading
    scan_files_count = 0
    scan_bytes_count = 0
    scan_truncated = False

    candidate_files: dict[str, dict[str, Any]] = {}
    parsed_info: dict[str, tuple[list[dict], set[str], set[str]]] = {}
    candidate_contents: dict[str, str] = {}

    for parent, dirs, names in os.walk(root, followlinks=False):
        directory = Path(parent)
        rel_dir = directory.relative_to(root).as_posix() if directory != root else ""

        # Prune excluded or denied directories
        pruned_dirs = []
        for d in sorted(dirs):
            d_rel = f"{rel_dir}/{d}" if rel_dir else d
            d_path = directory / d
            if d_path.is_symlink():
                continue
            if d.casefold() in {".git", ".mark2", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".coverage"}:
                continue
            if d_rel in user_exclusions or any(fnmatch.fnmatch(d_rel, pat) for pat in user_exclusions):
                continue
            if denied(d_rel, pol_data):
                continue
            pruned_dirs.append(d)
        dirs[:] = pruned_dirs

        for name in sorted(names):
            if name.casefold() in {".git", ".mark2", ".ds_store"}:
                continue
            path = directory / name
            rel_path = path.relative_to(root).as_posix()

            # Reject symlinks
            if path.is_symlink():
                continue

            # Check user exclusions
            if rel_path in user_exclusions or any(fnmatch.fnmatch(rel_path, pat) for pat in user_exclusions):
                continue

            # Check canonical project policy denial BEFORE any stat/hash/read!
            if denied(rel_path, pol_data):
                continue

            try:
                st = path.stat()
            except OSError:
                continue
            if not path.is_file():
                continue

            file_size = st.st_size

            # Enforce scan limits while traversing and BEFORE content reads
            if scan_files_count >= SCAN_MAX_FILES or (scan_bytes_count + file_size) > SCAN_MAX_BYTES:
                scan_truncated = True
                break

            scan_files_count += 1
            scan_bytes_count += file_size

            candidate_files[rel_path] = {
                "size": file_size,
                "executable": bool(st.st_mode & 0o111),
            }

            # Inspect Python files with AST parsing
            if rel_path.endswith(".py") and file_size <= 250_000:
                try:
                    code_bytes = path.read_bytes()
                    parsed_info[rel_path] = _parse_py_ast(code_bytes)
                    try:
                        candidate_contents[rel_path] = code_bytes.decode("utf-8", errors="replace")
                    except Exception:
                        pass
                except Exception:
                    pass

        if scan_truncated:
            break

    # 3. Score and match candidates
    scored: list[dict[str, Any]] = []

    for rel_path in candidate_files:
        score = 0
        justifications: list[dict[str, Any]] = []

        path_lower = rel_path.lower()
        stem = Path(rel_path).stem.lower()

        # Seed hint match
        if paths_hint and rel_path in paths_hint:
            score += 25
            justifications.append({
                "symbol": stem,
                "line": 1,
                "kind": "path_hint",
                "reason": f"Explicitly requested in seed path hints",
            })

        # Filename stem exact or token match
        for token in tokens:
            if token == stem:
                score += 20
                justifications.append({
                    "symbol": stem,
                    "line": 1,
                    "kind": "Module",
                    "reason": f"File stem matches query token '{token}'",
                })
            elif token in stem:
                score += 8
                justifications.append({
                    "symbol": stem,
                    "line": 1,
                    "kind": "Module",
                    "reason": f"File name partially matches query token '{token}'",
                })

        # Symbol definitions
        if rel_path in parsed_info:
            symbols, imports, test_funcs = parsed_info[rel_path]
            for sym in symbols:
                sym_lower = sym["name"].lower()
                for token in tokens:
                    if token == sym_lower:
                        score += 30
                        justifications.append({
                            "symbol": sym["name"],
                            "line": sym["line"],
                            "kind": sym["kind"],
                            "reason": f"Defines {sym['kind']} '{sym['name']}' exactly matching query token '{token}'",
                        })
                    elif token in sym_lower:
                        score += 10
                        justifications.append({
                            "symbol": sym["name"],
                            "line": sym["line"],
                            "kind": sym["kind"],
                            "reason": f"Defines {sym['kind']} '{sym['name']}' matching query token '{token}'",
                        })

        if score > 0:
            scored.append({
                "path": rel_path,
                "score": score,
                "justifications": justifications,
            })

    # 5. Dependency and test-companion expansion
    # Build module-to-file lookup
    module_to_file: dict[str, str] = {}
    for rel_path in candidate_files:
        if rel_path.endswith(".py"):
            p = Path(rel_path)
            module_to_file[p.stem] = rel_path
            # Also dotted module name
            parts = p.with_suffix("").parts
            module_to_file[".".join(parts)] = rel_path

    # Check companion test files or importers of scored modules
    top_paths = {item["path"] for item in scored}
    companions: list[dict[str, Any]] = []

    for rel_path, (symbols, imports, test_funcs) in parsed_info.items():
        if rel_path in top_paths:
            continue

        is_test_file = (
            "test" in Path(rel_path).name.lower()
            or "tests" in Path(rel_path).parts
            or bool(test_funcs)
        )

        for target_path in top_paths:
            target_stem = Path(target_path).stem
            # Does this file import the target module or its symbols?
            if target_stem in imports or any(s["name"] in imports for s in parsed_info.get(target_path, ([], set(), set()))[0]):
                comp_score = 15 if is_test_file else 7
                reason = (
                    f"Test suite importing target module '{target_stem}'"
                    if is_test_file
                    else f"Dependent module importing target '{target_stem}'"
                )
                companions.append({
                    "path": rel_path,
                    "score": comp_score,
                    "justifications": [{
                        "symbol": target_stem,
                        "line": 1,
                        "kind": "ImportDependency",
                        "reason": reason,
                    }],
                })
                break

    all_candidates = scored + companions
    # Deduplicate and sort by score descending, then path ascending
    seen_paths = set()
    unique_candidates = []
    for c in sorted(all_candidates, key=lambda x: (-x["score"], x["path"])):
        if c["path"] not in seen_paths:
            seen_paths.add(c["path"])
            unique_candidates.append(c)

    # 6. Enforce hard bounding limit and character budget
    candidate_limit = min(max_files, HARD_MAX_CANDIDATES)
    character_budget_used = 0
    character_budget_exhausted = False
    selected_candidates = []

    for c in unique_candidates:
        if len(selected_candidates) >= candidate_limit:
            break
        file_chars = candidate_files.get(c["path"], {}).get("size", len(candidate_contents.get(c["path"], "")))
        if selected_candidates and (character_budget_used + file_chars > max_characters):
            character_budget_exhausted = True
            continue
        selected_candidates.append(c)
        character_budget_used += file_chars

    omitted_count = max(0, len(unique_candidates) - len(selected_candidates))

    selected_paths = [c["path"] for c in selected_candidates]
    selected_justifications = []
    for c in selected_candidates:
        # Pick most specific justification
        best_j = c["justifications"][0] if c["justifications"] else {
            "symbol": Path(c["path"]).stem,
            "line": 1,
            "kind": "File",
            "reason": "Discovered candidate file matching task context",
        }
        selected_justifications.append({
            "path": c["path"],
            "symbol": best_j["symbol"],
            "line": best_j["line"],
            "kind": best_j["kind"],
            "reason": best_j["reason"],
        })

    # 7. Risk Classification & Complexity
    risk_reasons = risk_evidence(full_text, selected_paths)
    critical_files: list[dict[str, Any]] = []

    for p in selected_paths:
        p_reasons = risk_evidence("", [p])
        if p_reasons:
            parsed_r = json.loads(p_reasons[0])
            critical_files.append({
                "path": p,
                "rule": parsed_r.get("rule", "security"),
                "reason": f"Path matches risk rule '{parsed_r.get('rule')}'",
            })

    risk_class = "high" if (risk_reasons or critical_files) else "low"

    # Complexity classification
    num_files = len(selected_paths)
    if num_files <= 1:
        complexity_class = "XS"
    elif num_files <= 2:
        complexity_class = "S"
    elif num_files <= 8:
        complexity_class = "M"
    else:
        complexity_class = "L"

    return {
        "schema": "scope-proposal/v1",
        "objective": objective,
        "query_tokens": sorted(tokens),
        "files": selected_paths,
        "justifications": selected_justifications,
        "risk_class": risk_class,
        "complexity_class": complexity_class,
        "critical_files": critical_files,
        "requires_review": bool(critical_files or risk_class == "high"),
        "omitted_candidates_count": omitted_count,
        "bounded": True,
        "max_files": max_files,
        "candidate_limit": candidate_limit,
        "max_characters": max_characters,
        "character_budget_used": character_budget_used,
        "character_budget_exhausted": character_budget_exhausted,
        "scan_files_count": scan_files_count,
        "scan_bytes_count": scan_bytes_count,
        "scan_truncated": scan_truncated,
    }
