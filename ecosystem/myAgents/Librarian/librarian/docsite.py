"""Rebuild the readable side of a tidied folder: index, one web page, data cards and start pages.

Generated text sits between marker comments that carry its own hash. Text outside the markers is
never touched, and a generated block that was edited by hand is kept, with the new version
written beside the file as NAME.new.EXT.
"""
from __future__ import annotations

import fnmatch
import hashlib
import html
import json
import os
import posixpath
import re
import shlex
import stat
import time
from pathlib import Path
from urllib.parse import quote, unquote

from . import config, privacy, upkeep

CARD_LIMIT = 2 * 1024 * 1024
DAY = 24 * 60 * 60


# ---------------------------------------------------------------- writing generated text safely

def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _block(body: str) -> str:
    body = body.rstrip("\n") + "\n"
    return f"<!-- librarian:begin {_digest(body)} -->\n{body}<!-- librarian:end -->\n"


_BLOCK = upkeep.GENERATED_BLOCK


class Writer:
    def __init__(self, root: Path, log=None):
        self.root, self.log = root, log
        self.state = upkeep.load_state(root)
        self.made = set(self.state.get("generated", []))
        self.changed, self.notes = [], []

    def create(self, rel: str, text: str, mode: int | None = None) -> None:
        path = self.root / rel
        if self.log:
            self.log.mkdirs(path.parent)
            self.log.write(op="create", path=rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
        if mode:
            path.chmod(mode)
        self.made.add(rel)
        self.changed.append(rel)

    def replace(self, rel: str, text: str) -> None:
        path = self.root / rel
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(text, encoding="utf-8")
        os.chmod(temp, stat.S_IMODE(path.stat().st_mode))
        os.replace(temp, path)
        self.changed.append(rel)

    def block(self, rel: str, body: str) -> None:
        path = self.root / rel
        fresh = _block(body)
        if not os.path.lexists(path):
            self.create(rel, fresh)
            return
        current = path.read_text(encoding="utf-8", errors="replace")
        found = _BLOCK.search(current)
        if found and _digest(found[2]) == found[1]:
            updated = current[:found.start()] + fresh + current[found.end():]
            if updated != current:
                self.replace(rel, updated)
            return
        if found and found[1] == _digest(body.rstrip("\n") + "\n"):
            return  # Edited by hand, and nothing new to say.
        stem, ext = posixpath.splitext(rel)
        beside = f"{stem}.new{ext}"
        self.notes.append(f"{rel} was edited by hand and is kept. The new version is in {beside}.")
        if not os.path.lexists(self.root / beside):
            self.create(beside, fresh)
        elif beside in self.made:
            old = (self.root / beside).read_text(encoding="utf-8", errors="replace")
            match = _BLOCK.search(old)
            if old != fresh and match and _digest(match[2]) == match[1] and old == match[0]:
                self.replace(beside, fresh)

    def finish(self) -> None:
        state = upkeep.load_state(self.root)
        state["generated"] = sorted(self.made)
        if "hashes" in self.state:
            state["hashes"] = self.state["hashes"]
        upkeep.save_state(self.root, state)

    def hash_of(self, rel: str) -> str:
        """The file's hash, read again only when its size or time changed."""
        info = (self.root / rel).stat()
        cache = self.state.setdefault("hashes", {})
        row = cache.get(rel)
        if not row or row[:2] != [info.st_size, info.st_mtime_ns]:
            row = cache[rel] = [info.st_size, info.st_mtime_ns, upkeep.file_hash(self.root / rel)]
        return row[2]


# ---------------------------------------------------------------- what counts as a document

def code_dir(root: Path) -> str:
    """The Librarian code tree, relative to root, or "" when it lives elsewhere."""
    try:
        return upkeep.CODE_ROOT.relative_to(root).as_posix()
    except ValueError:
        return ""


def _secret(rel: str) -> bool:
    return any(config._secret_name(part) and not config._template_name(part) for part in rel.split("/"))


def documents(root: Path, archived: bool = False) -> list[tuple[str, bool]]:
    """(path, is historical) for every readable page."""
    out = []
    tops = [("docs", False), ("START_HERE.md", False), ("AGENTS.md", False)]
    code = code_dir(root)
    if code:
        tops += [(f"{code}/README.md", False), (f"{code}/docs", False)]
    if archived:
        tops.append(("archive", True))
    for top, historical in tops:
        if not (root / top).exists():
            continue
        for path in upkeep.walk_files(root / top):
            rel = path.relative_to(root).as_posix()
            if (path.suffix.lower() in (".md", ".markdown", ".txt") and not path.is_symlink()
                    and not _secret(rel) and not path.stem.endswith(".new")
                    and not path.name == "cleanup-preview.md"):
                out.append((rel, historical or rel.startswith("docs/data/archived/")))
    return sorted(set(out))


def title_of(text: str, rel: str) -> str:
    for line in text.splitlines()[:40]:
        match = re.match(r"#{1,3}\s+(.+?)\s*#*$", line)
        if match:
            return re.sub(r"[`*\[\]<>]", "", match[1])
    return posixpath.basename(rel)


# ---------------------------------------------------------------- cards for data files

def _fields(value) -> list[str]:
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, dict)), {})
    return [str(k) for k in value][:40] if isinstance(value, dict) else []


def card(writer: Writer, rel: str) -> str | None:
    root = writer.root
    path = root / rel
    if path.stat().st_size > CARD_LIMIT or _secret(rel):
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None
    title = posixpath.basename(rel)
    if isinstance(value, dict):
        title = next((value[k] for k in ("title", "name") if isinstance(value.get(k), str)), title)
    clean = lambda s: " ".join(str(s).split()).replace("`", "'").replace("<", "&lt;")[:80]
    fields = [clean(f) for f in _fields(value)]
    archived = rel.startswith("archive/")
    target = f"docs/data/{'archived/' + rel[len('archive/'):] if archived else rel.removeprefix('docs/')}.md"
    lines = [f"# Data: {clean(title)}", "",
             f"- File: [{posixpath.basename(rel)}]({quote(posixpath.relpath(rel, posixpath.dirname(target)))})",
             f"- Date: {time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime))}",
             f"- Size: {path.stat().st_size} bytes",
             f"- Fingerprint (sha256): {writer.hash_of(rel)}",
             f"- Kind: {'archived, not current' if archived else 'current'}",
             "- Fields: " + (", ".join(f"`{f}`" for f in fields) if fields else "none (not an object)")]
    body = "\n".join(lines)
    if privacy.find_secrets(body, ".md"):
        return None
    writer.block(target, body)
    return target


def cards(writer: Writer) -> list[str]:
    out = []
    for top in ("docs", "archive"):
        if (writer.root / top).is_dir():
            for path in upkeep.walk_files(writer.root / top, skip={"data"} if top == "docs" else ()):
                if path.suffix.lower() == ".json" and not path.is_symlink():
                    made = card(writer, path.relative_to(writer.root).as_posix())
                    if made:
                        out.append(made)
    return out


# ---------------------------------------------------------------- Markdown to HTML

def slug(heading: str, used: dict) -> str:
    base = re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-") or "section"
    count = used.get(base, 0)
    used[base] = count + 1
    return f"{base}-{count}" if count else base


def _inline(text: str, link) -> str:
    keep = []

    def hold(value: str) -> str:
        keep.append(value)
        return f"\x00{len(keep) - 1}\x00"

    text = text.replace("\x00", "")
    text = re.sub(r"`([^`]+)`", lambda m: hold(f"<code>{html.escape(m[1])}</code>"), text)

    def anchor(match):
        address = link(match[2].strip().strip("<>"))
        label = _inline(match[1], link)
        return hold(f'<a href="{html.escape(address)}">{label}</a>' if address else label)

    text = re.sub(r"!?\[((?:[^\[\]]|\[[^\]]*\])*)\]\(([^)]+)\)", anchor, text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    while "\x00" in text:
        text = re.sub("\x00(\\d+)\x00", lambda m: keep[int(m[1])], text)
    return text


def markdown(text: str, link=lambda a: a, prefix: str = "") -> str:
    """A small converter for headings, lists, tables, quotes, code and inline marks."""
    lines = re.sub(r"<!--.*?-->", "", text, flags=re.S).splitlines()
    out, used, lists, i = [], {}, [], 0

    def close(depth=0):
        while len(lists) > depth:
            out.append(f"</li></{lists.pop()[1]}>")

    while i < len(lines):
        line = lines[i]
        fence = re.match(r"\s*(```+|~~~+)", line)
        item = re.match(r"(\s*)([-*+]|\d+[.)])\s+(.*)", line)
        heading = re.match(r"(#{1,6})\s+(.*?)\s*#*$", line)
        if fence:
            close()
            end = i + 1
            while end < len(lines) and not lines[end].strip().startswith(fence[1]):
                end += 1
            out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:end])) + "</code></pre>")
            i = end + 1
            continue
        if item:
            indent, tag = len(item[1]), "ul" if item[2] in "-*+" else "ol"
            while lists and indent < lists[-1][0]:
                out.append(f"</li></{lists.pop()[1]}>")
            if not lists or indent > lists[-1][0]:
                lists.append((indent, tag))
                out.append(f"<{tag}><li>")
            else:
                out.append("</li><li>")
            out.append(_inline(item[3], link))
        elif lists and line.startswith((" ", "\t")) and line.strip():
            out.append(" " + _inline(line.strip(), link))
        elif not line.strip():
            following = lines[i + 1] if i + 1 < len(lines) else ""
            if not re.match(r"\s*([-*+]|\d+[.)])\s", following) and not following.startswith((" ", "\t")):
                close()
        elif heading:
            close()
            level = len(heading[1])
            anchor = slug(heading[2], used)
            out.append(f'<h{level} id="{prefix}{anchor}">{_inline(heading[2], link)}</h{level}>')
        elif re.match(r"\s*([-*_])(\s*\1){2,}\s*$", line):
            close()
            out.append("<hr>")
        elif line.startswith("|") and i + 1 < len(lines) and re.match(r"\|?[\s:|\-]+\|?\s*$", lines[i + 1]):
            close()
            cells = lambda row: [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]
            out.append("<table><tr>" + "".join(f"<th>{_inline(c, link)}</th>" for c in cells(line)) + "</tr>")
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                out.append("<tr>" + "".join(f"<td>{_inline(c, link)}</td>" for c in cells(lines[i])) + "</tr>")
                i += 1
            out.append("</table>")
            continue
        elif line.startswith(">"):
            close()
            quoted = []
            while i < len(lines) and lines[i].startswith(">"):
                quoted.append(lines[i][1:].strip())
                i += 1
            out.append(f"<blockquote><p>{_inline(' '.join(quoted), link)}</p></blockquote>")
            continue
        else:
            close()
            words = [line.strip()]
            while (i + 1 < len(lines) and lines[i + 1].strip()
                   and not re.match(r"(\s*([-*+]|\d+[.)])\s|#{1,6}\s|\s*```|\||>)", lines[i + 1])):
                i += 1
                words.append(lines[i].strip())
            out.append(f"<p>{_inline(' '.join(words), link)}</p>")
        i += 1
    close()
    return "\n".join(out)


_STYLE = """body{font:16px/1.6 -apple-system,system-ui,sans-serif;margin:0 auto;max-width:52rem;padding:2rem 1rem;
color:#1c1c1e;background:#fff}nav li{margin:.1rem 0}article{border-top:1px solid #ccc;margin-top:3rem}
.path{color:#666;font-size:.85rem}pre{background:#f4f4f5;padding:.8rem;overflow-x:auto}code{font-size:.9em}
table{border-collapse:collapse;display:block;overflow-x:auto}td,th{border:1px solid #ccc;padding:.3rem .6rem}
@media(prefers-color-scheme:dark){body{color:#e8e8ea;background:#1c1c1e}pre{background:#2a2a2e}a{color:#8ab4ff}}"""


def web_page(root: Path, pages: list[tuple[str, str]]) -> str:
    anchors = {rel: "doc-" + re.sub(r"\W+", "-", rel).strip("-").lower() + "-" + _digest(rel)[:4] for rel, _ in pages}

    def linker(source):
        def link(address):
            if re.match(r"(?i)(https?|mailto):", address):
                return address
            if re.match(r"(?i)[a-z][a-z0-9+.\-]*:", address):
                return ""
            path, _, part = address.partition("#")
            if not path:
                return f"#{anchors[source]}-{part}"
            target = posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(path)))
            if target in anchors:
                return "#" + anchors[target] + (f"-{part}" if part else "")
            return quote(posixpath.relpath(target, "docs"))
        return link

    contents = "".join(f'<li><a href="#{anchors[rel]}">{html.escape(title_of(text, rel))}</a> '
                       f'<span class="path">{html.escape(rel)}</span></li>\n' for rel, text in pages)
    articles = "".join(f'<article id="{anchors[rel]}">\n<p class="path">{html.escape(rel)}</p>\n'
                       f'{markdown(text, linker(rel), anchors[rel] + "-")}\n</article>\n' for rel, text in pages)
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>Documents</title>\n<style>{_STYLE}</style></head><body>\n"
            f"<h1>Documents</h1>\n<p>Current documents only. Older files are in the archive folder.</p>\n"
            f"<nav><ul>\n{contents}</ul></nav>\n{articles}</body></html>\n")


# ---------------------------------------------------------------- the files apply creates

def _launcher(root: Path) -> str:
    code = code_dir(root)
    build = posixpath.dirname(code) if code else ""
    tree = f'"$root"/{shlex.quote(code)}' if code else shlex.quote(str(upkeep.CODE_ROOT))
    venv = f'"$root"/{shlex.quote(build + "/app/nexus-librarian/.venv/bin/python")}' if build else '""'
    return f"""#!/bin/sh
# Librarian lookup and refresh for this folder. Try: .librarian/lib toc
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
py={venv}
[ -x "$py" ] || py=$(command -v python3.12 || echo /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12)
exec "$py" -I -B -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from librarian.upkeep import main; sys.exit(main())' {tree} --root "$root" "$@"
"""


_DOCS_COMMAND = """#!/bin/sh
# Refresh the documents, then open them.
cd -- "$(dirname -- "$0")" || exit 1
.librarian/lib refresh || echo "Refresh failed; opening the pages from last time."
open docs/index.html
"""

_LIBRARIAN_COMMAND = """#!/bin/sh
# Refresh the documents, open them, and show the lookup commands.
cd -- "$(dirname -- "$0")" || exit 1
.librarian/lib refresh || echo "Refresh failed; opening the pages from last time."
open docs/index.html
cat <<'HELP'

Lookup commands. Run them from this folder:
  .librarian/lib toc
  .librarian/lib find "words"
  .librarian/lib get "path#section"
  .librarian/lib context "question" --budget 2000
Add --archived to include old files.
HELP
exec "${SHELL:-/bin/zsh}" -i
"""

_AGENTS = """# For AI agents

Read START_HERE.md first. Look things up before reading whole files:

    .librarian/lib toc
    .librarian/lib find "words"
    .librarian/lib get "path#section"
    .librarian/lib context "question" --budget 2000

Every result starts with `path:start-end`.

- Current documents are in `docs/` and in the Librarian code tree's `docs/`.
- `archive/` and results marked historical are not current. Add `--archived` only to study the past.
- Do not move or rename `Nexus-1.0.0/`, `medicycler-github/`, or the hidden `evolution-0.3.0`,
  `nexus-librarian`, `repair-0.2.*` folders and `librarian-run`. Git and Python record their full paths.
- To move things, run `.librarian/lib preview`, show the person the plan, and apply only what they approve.
"""


def install(root: Path, log) -> list[str]:
    """Create the commands and agent notes once, then build the pages."""
    writer = Writer(root, log)
    for folder in ("docs", "archive"):
        log.mkdirs(root / folder)
    if not os.path.lexists(root / "AGENTS.md"):
        writer.create("AGENTS.md", _AGENTS)
    (root / upkeep.HOME_DIR).mkdir(exist_ok=True)
    if not os.path.lexists(root / upkeep.HOME_DIR / "lib"):
        writer.create(f"{upkeep.HOME_DIR}/lib", _launcher(root), 0o755)
    for name, text in zip(upkeep.COMMANDS, (_DOCS_COMMAND, _LIBRARIAN_COMMAND)):
        if not os.path.lexists(root / name):
            writer.create(name, text, 0o755)
    writer.finish()
    return refresh(root, inbox=False)


# ---------------------------------------------------------------- refresh

def sweep_inbox(root: Path, now: float) -> list[str]:
    """Loose files nobody names, older than a day, go to archive/inbox/."""
    moved, log = [], None
    loose = []
    for path in sorted(root.iterdir()):
        name = path.name
        if (name.startswith(".") or name in upkeep.VISIBLE or path.is_symlink() or not path.is_file()
                or any(fnmatch.fnmatchcase(name, p) for p in upkeep.HIDE) or path.stem.endswith(".new")
                or _secret(name)):
            continue
        info = path.stat()
        if now - max(info.st_mtime, getattr(info, "st_birthtime", 0)) < DAY:
            continue
        if any(str(path) in (upkeep.read_text(Path.home() / s) or "") for s in upkeep.SETTINGS):
            continue
        loose.append(path)
    named = upkeep.named_in(root, [p.name for p in loose])
    for path in loose:
        name = path.name
        if named[name]:
            continue
        target = f"archive/inbox/{name}"
        number = 2
        while os.path.lexists(root / target):
            target = f"archive/inbox/{path.stem}-{number}{path.suffix}"
            number += 1
        log = log or upkeep.Log(root, "inbox")
        log.move(name, target)
        moved.append(f"Moved {name} to {target} (undo with `.librarian/lib undo`).")
    return moved


def broken_links(root: Path, pages: list[tuple[str, str]]) -> list[str]:
    """One line for each page with links that lead nowhere."""
    out = []
    for rel, text in pages:
        fenced, missing = False, []
        for number, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("```"):
                fenced = not fenced
            if fenced:
                continue
            for address in upkeep._LINK.findall(re.sub(r"`[^`]*`", "", line)):
                path = unquote(address.split("#", 1)[0].split(' "', 1)[0].strip())
                if not path or re.match(r"[a-zA-Z][\w+.\-]*:", path):
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), path))
                if target in ("docs/INDEX.md", "docs/index.html"):
                    continue  # Written by the same refresh.
                if not (root / posixpath.dirname(rel) / path).exists():
                    missing.append((number, address))
        if missing:
            count = f"{len(missing)} links to missing files, first" if len(missing) > 1 else "a link to a missing file"
            out.append(f"{rel}:{missing[0][0]} has {count}: {missing[0][1]}")
    return out


def _start_here(root: Path, listed: list[tuple[str, str]]) -> str:
    what = {"docs": "current documents; open `docs/index.html`", "archive": "old files, kept but not current",
            "Nexus-1.0.0": "Librarian code and builds", "medicycler-github": "the Medicycler project",
            "Start Docs.command": "double-click to refresh and read the documents",
            "Open Librarian.command": "the same, then a shell with the lookup commands",
            "AGENTS.md": "rules for AI agents"}
    lines = ["# Start here", "", "## What is in this folder", ""]
    lines += [f"- `{name}`: {text}" for name, text in what.items() if (root / name).exists()]
    lines += ["", "## Look something up", "", "```sh", ".librarian/lib toc", '.librarian/lib find "words"',
              '.librarian/lib get "path#section"', '.librarian/lib context "question" --budget 2000', "```",
              "", "## Current documents", ""]
    own = [(rel, text) for rel, text in listed if rel.startswith("docs/") and not rel.startswith("docs/data/")
           and rel != "docs/INDEX.md"]
    lines += [f"- [{title_of(text, rel)}]({quote(rel)})" for rel, text in own[:25]]
    lines += ["", f"Everything is listed in [docs/INDEX.md](docs/INDEX.md)."]
    return "\n".join(lines)


def refresh(root: Path, inbox: bool = True, now: float | None = None) -> list[str]:
    root = upkeep.say_path(root)
    report = sweep_inbox(root, time.time() if now is None else now) if inbox else []
    writer = Writer(root)
    made_cards = cards(writer)

    def read(items):
        return [(rel, upkeep.read_text(root / rel) or "") for rel, historical in items if not historical]

    flags = []
    unexpected = sorted(p.name for p in root.iterdir() if not p.name.startswith(".") and p.name not in upkeep.VISIBLE
                        and not any(fnmatch.fnmatchcase(p.name, h) for h in upkeep.HIDE))
    flags += [f"Unexpected item in the main folder: {name}" for name in unexpected]
    listed = read(documents(root))
    writer.block("START_HERE.md", _start_here(root, listed))
    if len((root / "START_HERE.md").read_text(encoding="utf-8", errors="replace").splitlines()) > 100:
        flags.append("START_HERE.md is over 100 lines.")
    listed = [(r, t) for r, t in read(documents(root)) if r != "docs/INDEX.md"]
    flags += broken_links(root, listed)
    index = ["# Index", "", "Current documents. Archived files are not listed; search them with `--archived`.", ""]
    for rel, text in listed:
        index.append(f"- [{title_of(text, rel)}]({quote(posixpath.relpath(rel, 'docs'))}) `{rel}`")
    old = [c for c in made_cards if c.startswith("docs/data/archived/")]
    if old:
        index += ["", f"{len(old)} cards for archived data files are in `docs/data/archived/`."]
    flags += writer.notes
    if flags:
        index += ["", "## Needs attention", ""] + [f"- {flag.replace('<', '&lt;')}" for flag in flags]
    before = len(writer.notes)
    writer.block("docs/INDEX.md", "\n".join(index))
    listed = read(documents(root))
    writer.block("docs/index.html", web_page(root, listed).rstrip("\n"))
    writer.finish()
    from . import lookup
    count = lookup.update(root)
    report += flags + writer.notes[before:]
    report.append(f"{len(writer.changed)} files written, {count} documents re-indexed.")
    return report
