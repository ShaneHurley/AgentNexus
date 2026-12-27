"""Keep one folder tidy where it is: preview, apply an approved plan, undo, refresh.

`preview` writes one plan file and changes nothing else. `apply` moves whole files and folders
exactly as that plan lists them. It never edits, deletes or overwrites a file of yours, and it
writes each step to an undo log before taking it. Standard library only, no network.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import posixpath
import re
import stat
import sys
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

HOME_DIR = ".librarian"
CODE_ROOT = Path(__file__).resolve().parents[1]

# The layout. Anything not named here stays where it is and is reported as unexpected.
COMMANDS = ("Start Docs.command", "Open Librarian.command")
VISIBLE = ("START_HERE.md", "AGENTS.md", *COMMANDS, "docs", "archive", "Nexus-1.0.0", "medicycler-github")
NEVER_MOVE = ("Nexus-1.0.0", "medicycler-github")
HIDE = ("evolution-0.3.0", "nexus-librarian", "repair-0.2.*", "librarian-run")
# (name pattern, "file" or "folder" or "", destination folder, group title, also report who still names it)
RULES = (
    ("reports", "folder", "docs", "Current notes, into docs/", False),
    ("research_notes", "folder", "docs", "Current notes, into docs/", False),
    ("*.zip", "file", "archive/releases", "Release files, into archive/releases/", False),
    ("*.zip.sha256", "file", "archive/releases", "Release files, into archive/releases/", False),
    ("*Build_Plan.docx", "file", "archive/releases", "Release files, into archive/releases/", False),
    ("*Fix_Plan*.docx", "file", "archive/releases", "Release files, into archive/releases/", False),
    ("*Fix_Plan*.md", "file", "archive/releases", "Release files, into archive/releases/", False),
    ("*Clean_Install*.json", "file", "archive/releases", "Release files, into archive/releases/", False),
    ("Nexus_Review*", "folder", "archive/reviews", "Old reviews and builds, into archive/reviews/", False),
    ("review-0.3.0-*", "folder", "archive/reviews", "Old reviews and builds, into archive/reviews/", False),
    ("build-0.3.2", "folder", "archive/reviews", "Old reviews and builds, into archive/reviews/", False),
    ("investigation-0.3.0", "folder", "archive/reviews", "Old reviews and builds, into archive/reviews/", False),
    ("handoff", "folder", "archive/reviews", "Old reviews and builds, into archive/reviews/", False),
    ("START-HERE.md", "file", "archive", "Replaced pages and scripts, into archive/", False),
    ("finish-librarian-1.1.0", "file", "archive", "Replaced pages and scripts, into archive/", True),
    ("HELIUM-*.md", "file", "archive/medicycler-notes", "Medicycler notes, into archive/medicycler-notes/", True),
    ("MEDICYCLER-*.md", "file", "archive/medicycler-notes",
     "Medicycler notes, into archive/medicycler-notes/", True),
)

SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv", HOME_DIR}
SETTINGS = (".zshrc", ".zprofile", ".zshenv", ".zlogin", ".bashrc", ".bash_profile", ".profile",
            ".claude.json", ".claude/settings.json", ".claude/settings.local.json", ".codex/config.toml",
            ".cursor/mcp.json", ".gemini/settings.json",
            "Library/Application Support/Claude/claude_desktop_config.json")
CODE_EXT = {".py", ".sh", ".command", ".js", ".mjs", ".ts", ".toml", ".yaml", ".yml", ".plist"}
SETTING_NAMES = {".mcp.json", "mcp.json", "settings.json", "settings.local.json", "package.json", "launch.json"}
TEXT_LIMIT = 2 * 1024 * 1024
_LINK = re.compile(r"\]\(\s*<?([^)<>\n]+?)>?\s*\)")
_QUOTED = re.compile(r"""["'`]([^"'`\n]{1,300})["'`]""")
_BARE = re.compile(r"[A-Za-z0-9_.\-%]*(?:/[A-Za-z0-9_.\-%]+)+|[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)+")


GENERATED_BLOCK = re.compile(r"<!-- librarian:begin ([0-9a-f]{16}) -->\n(.*?)<!-- librarian:end -->\n?", re.S)


class Refused(SystemExit):
    pass


# ---------------------------------------------------------------- small file helpers

def say_path(root: Path) -> Path:
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise Refused(f"Not a folder: {root}")
    if root in (Path.home(), Path(root.anchor)):
        raise Refused("Pick a single folder, not your whole home folder or disk.")
    return root


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_text(path: Path) -> str | None:
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > TEXT_LIMIT:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def walk_files(top: Path, skip=()):
    """Every file and link below top, without Git history, dependencies or virtual environments."""
    if top.is_file() or top.is_symlink():
        yield top
        return
    for folder, dirs, names in os.walk(top):
        keep = []
        for name in sorted(dirs):
            path = Path(folder) / name
            if path.is_symlink():
                yield path
            elif name not in SKIP_DIRS and name not in skip and not (path / "pyvenv.cfg").exists():
                keep.append(name)
        dirs[:] = keep
        for name in sorted(names):
            yield Path(folder) / name


def fingerprint(path: Path, ignore: Path | None = None) -> tuple[str, list[str]]:
    """(one hash for everything at path, the relative names of its files)."""
    digest = hashlib.sha256()
    names = []

    def add(item: Path, rel: str):
        if item == ignore or item.name == ".DS_Store":
            return
        if item.is_symlink():
            digest.update(f"L\0{rel}\0{os.readlink(item)}\0".encode())
        elif item.is_file():
            digest.update(f"F\0{rel}\0{file_hash(item)}\0".encode())
        else:
            digest.update(f"S\0{rel}\0".encode())
        names.append(rel)

    if path.is_symlink() or path.is_file():
        add(path, path.name)
    else:
        for folder, dirs, files in os.walk(path):
            dirs.sort()
            base = Path(folder)
            for name in dirs:
                if (base / name).is_symlink():
                    add(base / name, (base / name).relative_to(path).as_posix())
            if not dirs and not files:
                digest.update(f"D\0{base.relative_to(path).as_posix()}\0".encode())
            for name in sorted(files):
                add(base / name, (base / name).relative_to(path).as_posix())
    return digest.hexdigest(), sorted(names)


def holds_checkout(path: Path) -> str:
    """Why a folder must not move: Git data and virtual environments record absolute paths."""
    if not path.is_dir():
        return ""
    for folder, dirs, files in os.walk(path):
        if ".git" in dirs or ".git" in files:
            return "it holds a Git checkout"
        if "pyvenv.cfg" in files:
            return "it holds a Python virtual environment"
    return ""


def state_path(root: Path) -> Path:
    return root / HOME_DIR / "state.json"


def load_state(root: Path) -> dict:
    try:
        return json.loads(state_path(root).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(root: Path, state: dict) -> None:
    text = json.dumps(state, indent=1, sort_keys=True) + "\n"
    target = state_path(root)
    if target.is_file() and target.read_text(encoding="utf-8") == text:
        return
    target.parent.mkdir(exist_ok=True)
    temp = target.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, target)


# ---------------------------------------------------------------- the undo log

class Log:
    """One line per step, on disk before the step is taken."""

    def __init__(self, root: Path, kind: str):
        folder = root / HOME_DIR / "undo"
        folder.mkdir(parents=True, exist_ok=True)
        number = 1 + max((int(p.name.split("-")[0]) for p in folder.glob("[0-9]*-*.jsonl*")), default=0)
        self.path = folder / f"{number:04d}-{kind}.jsonl"
        self.root = root

    def write(self, **step) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(step) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def mkdirs(self, folder: Path) -> None:
        missing = []
        while not folder.exists():
            missing.append(folder)
            folder = folder.parent
        for item in reversed(missing):
            self.write(op="mkdir", path=item.relative_to(self.root).as_posix())
            item.mkdir()

    def move(self, src: str, dst: str) -> None:
        source, target = self.root / src, self.root / dst
        self.mkdirs(target.parent)
        if os.path.lexists(target):
            raise Refused(f"{dst} already exists. Stopped; `undo` puts back what was moved.")
        self.write(op="move", src=src, dst=dst)
        os.rename(source, target)


def set_hidden(path: Path, hidden: bool) -> bool:
    """Set or clear the macOS hidden flag. False where the system has no such flag."""
    if not hasattr(os, "chflags"):
        return False
    flags = path.lstat().st_flags
    os.chflags(path, flags | stat.UF_HIDDEN if hidden else flags & ~stat.UF_HIDDEN, follow_symlinks=False)
    return True


def is_hidden(path: Path) -> bool:
    return bool(getattr(path.lstat(), "st_flags", 0) & stat.UF_HIDDEN)


# ---------------------------------------------------------------- the reference check

def relocated(rel: str, moves: dict) -> str:
    for old, new in moves.items():
        if rel == old or rel.startswith(old + "/"):
            return new + rel[len(old):]
    return rel


def _tokens(line: str):
    links = set(_LINK.findall(line))
    for token in links:
        yield token, True
    for token in set(_QUOTED.findall(line)) | set(_BARE.findall(line)):
        if token not in links and ("/" in token or re.search(r"\.[A-Za-z0-9]{1,8}$", token)):
            yield token, False


def broken_by(root: Path, moves: dict, ignore: set) -> list[dict]:
    """Every reference in a readable file under root that would stop working after these moves."""
    found = {}
    absolute = {}
    home = str(Path.home())
    for old in moves:
        forms = [f"{root}/{old}"]
        if str(root).startswith(home + "/"):
            tail = str(root)[len(home):]
            forms += [f"~{tail}/{old}", f"$HOME{tail}/{old}"]
        for form in forms:
            absolute[form] = old
    any_absolute = re.compile("(" + "|".join(map(re.escape, sorted(absolute, key=len, reverse=True)))
                              + r")(?![\w\-]|\.\w)") if absolute else None
    exists = {}

    def present(rel: str) -> bool:
        if rel not in exists:
            exists[rel] = os.path.lexists(root / rel)
        return exists[rel]

    for path in walk_files(root):
        rel = path.relative_to(root).as_posix()
        if rel in ignore or path.is_symlink():
            if path.is_symlink() and rel not in ignore:
                value = os.readlink(path)
                target = posixpath.normpath(value if value.startswith("/") else
                                            posixpath.join(str(root), posixpath.dirname(rel), value))
                if target.startswith(str(root) + "/"):
                    inner = target[len(str(root)) + 1:]
                    after = posixpath.dirname(relocated(rel, moves))
                    still = (relocated(inner, moves) == inner if value.startswith("/") else
                             posixpath.normpath(posixpath.join(after, value)) == relocated(inner, moves))
                    owner = next((o for o in moves if inner == o or inner.startswith(o + "/")), "") or next(
                        (o for o in moves if rel.startswith(o + "/")), "")
                    if not still and owner:
                        found[(rel, owner)] = {"file": rel, "item": owner, "line": 0, "text": f"shortcut to {value}"}
            continue
        text = read_text(path)
        if text is None:
            continue
        holder = next((o for o in moves if rel == o or rel.startswith(o + "/")), "")
        # A file that stays put can only lose a reference that spells out a moving name.
        if not holder and not any(name in text for name in moves):
            continue
        folder = posixpath.dirname(rel)
        new_folder = posixpath.dirname(relocated(rel, moves))
        for number, line in enumerate(text.splitlines(), 1):
            if len(line) > 5000:
                line = line[:5000]
            if any_absolute:
                for match in any_absolute.finditer(line):
                    item = absolute[match[1]]
                    found.setdefault((rel, item), {"file": rel, "item": item, "line": number, "text": match[1]})
            for raw, is_link in _tokens(line):
                token = unquote(raw.split("#", 1)[0].strip()).rstrip(".,:;")
                if not token or token.startswith(("/", "~", "$")) or "://" in token or "\n" in token:
                    continue
                target = posixpath.normpath(posixpath.join(folder, token))
                if target == "." or target.startswith("..") or not present(target):
                    continue
                moved = relocated(target, moves)
                if posixpath.normpath(posixpath.join(new_folder, token)) == moved:
                    continue
                item = next((o for o in moves if target == o or target.startswith(o + "/")), holder)
                if item:
                    found.setdefault((rel, item), {"file": rel, "item": item, "line": number, "text": raw[:120]})
    for name in SETTINGS:
        path = Path.home() / name
        text = read_text(path)
        if text and any_absolute:
            # Only the matched path is kept: these files can hold keys.
            for match in any_absolute.finditer(text):
                item = absolute[match[1]]
                found.setdefault((f"~/{name}", item), {"file": f"~/{name}", "item": item, "line": 0, "text": match[1]})
    agents = Path.home() / "Library/LaunchAgents"
    for path in sorted(agents.glob("*.plist")) if agents.is_dir() and any_absolute else ():
        for match in any_absolute.finditer(read_text(path) or ""):
            item = absolute[match[1]]
            name = f"~/Library/LaunchAgents/{path.name}"
            found.setdefault((name, item), {"file": name, "item": item, "line": 0, "text": match[1]})
    return [found[key] for key in sorted(found)]


def is_live(root: Path, name: str, moves: dict) -> bool:
    """A program or setting in use today, as opposed to an old record that mentions a path."""
    if name.startswith("~/"):
        return True
    top = name.split("/", 1)[0]
    if any(fnmatch.fnmatchcase(top, p) for p in HIDE) or name != relocated(name, moves):
        return False
    if top == "Nexus-1.0.0" and not name.startswith("Nexus-1.0.0/build-002/tree/"):
        return False
    path = root / name
    if path.suffix.lower() in CODE_EXT or path.name in SETTING_NAMES:
        return True
    try:
        with path.open("rb") as handle:
            return not path.suffix and handle.read(2) == b"#!"
    except OSError:
        return False


def named_in(root: Path, names: list[str], moving=()) -> dict[str, list[str]]:
    """{name: current files that mention it}, in one pass.

    Hidden and archived folders, older builds and files that move at the same time are old
    records, so what they mention is not in use.
    """
    out = {name: [] for name in names}
    if not names:
        return out
    pattern = re.compile(r"(?<![\w.\-])(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
                         + r")(?![\w\-]|\.\w)")
    try:
        own_code = (CODE_ROOT / "librarian/upkeep.py").relative_to(root).as_posix()
    except ValueError:
        own_code = ""
    tops = [p for p in sorted(root.iterdir()) if p.name != "archive" and p.name not in moving
            and not any(fnmatch.fnmatchcase(p.name, h) for h in HIDE if h != "librarian-run")]
    if (root / "Nexus-1.0.0") in tops:
        tops[tops.index(root / "Nexus-1.0.0")] = root / "Nexus-1.0.0/build-002/tree"
    for top in tops:
        if not os.path.lexists(top):
            continue
        for path in walk_files(top, skip={"archive", "tests"}):
            rel = path.relative_to(root).as_posix()
            if rel == own_code or path.name == "cleanup-preview.md":
                continue
            # Lists that Librarian generated name everything, which is not use.
            for name in set(pattern.findall(GENERATED_BLOCK.sub("", read_text(path) or ""))):
                if rel != name:
                    out[name].append(rel)
    return out


# ---------------------------------------------------------------- preview

def rule_for(path: Path):
    for pattern, kind, dest, group, check_use in RULES:
        if (fnmatch.fnmatchcase(path.name, pattern)
                and (kind != "folder" or path.is_dir()) and (kind != "file" or path.is_file())):
            return dest, group, check_use
    return None


def build_plan(root: Path, plan_file: Path) -> dict:
    wanted, held, hide, unexpected = {}, {}, [], []
    plan_rel = plan_file.relative_to(root).as_posix() if root in plan_file.parents else ""
    for path in sorted(root.iterdir(), key=lambda p: p.name):
        name = path.name
        if name.startswith(".") or name in VISIBLE:
            continue
        if any(fnmatch.fnmatchcase(name, p) for p in HIDE):
            if not is_hidden(path):
                hide.append(name)
            continue
        rule = rule_for(path)
        if not rule or path.is_symlink():
            unexpected.append(name)
            continue
        dest, group, check_use = rule
        why = holds_checkout(path)
        if not why and os.path.lexists(root / dest / name):
            why = f"{dest}/{name} already exists"
        if why:
            held[name] = why
        else:
            wanted[name] = {"src": name, "dst": f"{dest}/{name}", "group": group, "check_use": check_use}
    ignore = {plan_rel} if plan_rel else set()
    while True:
        moves = {name: row["dst"] for name, row in wanted.items()}
        breaks = broken_by(root, moves, ignore)
        unsafe = {}
        for row in breaks:
            if row["item"] in wanted and is_live(root, row["file"], moves):
                unsafe.setdefault(row["item"], f"{row['file']} uses it (line {row['line']})")
        if not unsafe:
            break
        for name, why in unsafe.items():
            held[name] = why
            del wanted[name]
    moves_list = []
    named = named_in(root, [n for n, row in wanted.items() if row["check_use"]], wanted)
    for name, row in sorted(wanted.items()):
        row["fp"], row["files"] = fingerprint(root / name, plan_file)
        row["folder"] = (root / name).is_dir()
        if row.pop("check_use"):
            row["still_named_in"] = named[name]
        moves_list.append(row)
    create = [name for name in ("docs", "archive", "START_HERE.md", "AGENTS.md", *COMMANDS, f"{HOME_DIR}/lib")
              if not os.path.lexists(root / name)]
    body = {"root": str(root), "plan_file": plan_rel, "moves": moves_list, "hide": hide, "create": create}
    body["id"] = plan_id(body)
    return {**body, "held": held, "unexpected": unexpected, "breaks": breaks}


def plan_id(body: dict) -> str:
    keep = {key: body[key] for key in ("root", "plan_file", "moves", "hide", "create")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def quote(text: str) -> str:
    return '"' + re.sub(r'(["\\$`])', r"\\\1", text) + '"'


def command_line(root: Path, *args: str) -> str:
    runner = root / "librarian-run"
    if not runner.is_file():
        runner = CODE_ROOT / "librarian.sh"
    return " ".join([quote(str(runner)), "upkeep", *args])


def in_current_use(name: str, moved: dict) -> bool:
    """A note people still read: not hidden, not an older build, not itself on its way to the archive."""
    top = name.split("/", 1)[0]
    if any(fnmatch.fnmatchcase(top, p) for p in HIDE) or moved.get(top, "docs/").split("/")[0] != "docs":
        return False
    return top != "Nexus-1.0.0" or name.startswith("Nexus-1.0.0/build-002/tree/")


def plan_text(plan: dict, plan_file: Path) -> str:
    root = Path(plan["root"])
    moves, hide, create, held = plan["moves"], plan["hide"], plan["create"], plan["held"]
    moved = {row["src"]: row["dst"] for row in moves}
    out = ["# Cleanup preview", "",
           f"Folder: `{root}`. **Nothing has been changed.** This file is the only thing that was written.", "",
           f"- {len(moves)} items would move ({sum(len(r['files']) for r in moves)} files). Nothing is edited or deleted.",
           f"- {len(hide)} items would be hidden in Finder, without moving.",
           f"- {len(create)} new items would be created.",
           f"- {len(held)} items were checked and would stay where they are.", ""]
    if moves or hide or create:
        command = command_line(root, "apply", quote(str(plan_file)), "--approve", plan["id"], "--root", quote(str(root)))
        out += ["## To apply it", "", "Run this one command. It refuses if anything listed here has changed since.", "",
                "```bash", command, "```", "", "To put everything back afterwards:", "",
                "```bash", command_line(root, "undo", "--root", quote(str(root))), "```", ""]
    groups = defaultdict(list)
    for row in moves:
        groups[row["group"]].append(row)
    for group in dict.fromkeys(rule[3] for rule in RULES):
        rows = groups.get(group)
        if not rows:
            continue
        out += [f"## Move: {group} ({len(rows)})", ""]
        for row in rows:
            size = f" (folder, {len(row['files'])} files)" if row["folder"] else ""
            out.append(f"- `{row['src']}` → `{row['dst']}`{size}")
            if row.get("still_named_in") == []:
                out.append("  - Checked: nothing in use today names it.")
            elif row.get("still_named_in"):
                named = ", ".join(f"`{n}`" for n in row["still_named_in"][:8])
                more = len(row["still_named_in"]) - 8
                out.append(f"  - **Check:** still named in {named}" + (f" and {more} more" if more > 0 else ""))
        out.append("")
    if hide:
        out += [f"## Hide in place, not moved ({len(hide)})", ""] + [f"- `{n}`" for n in hide] + [""]
    if create:
        out += [f"## New ({len(create)})", ""] + [f"- `{n}`" for n in create] + [
            "", "`docs/` also gets an index, one web page and a short card for each report-style JSON file.", ""]
    if held:
        out += [f"## Checked and left where it is ({len(held)})", ""]
        out += [f"- `{name}`: {why}" for name, why in sorted(held.items())] + [""]
    if plan["unexpected"]:
        out += [f"## No rule for these, so they stay ({len(plan['unexpected'])})", ""]
        out += [f"- `{name}`" for name in plan["unexpected"]] + [""]
    breaks = [row for row in plan["breaks"] if row["item"] in moved]
    out += [f"## References that would stop working ({len(breaks)})", "",
            "None of these is in a program or setting in use today, or the item would have stayed put." if breaks
            else "None found.", ""]
    current = [row for row in breaks if in_current_use(row["file"], moved)]
    if current:
        out += [f"### Look at these first: current notes that would point at the old place ({len(current)})", ""]
        out += [f"- `{r['file']}`" + (f" line {r['line']}" if r["line"] else "") + f": `{r['item']}`"
                for r in current] + [""]
    by_item = defaultdict(list)
    for row in breaks:
        by_item[row["item"]].append(row)
    for item, rows in sorted(by_item.items()):
        out += [f"### Because `{item}` moves ({len(rows)} files)", ""]
        out += [f"- `{r['file']}`" + (f" line {r['line']}" if r["line"] else "") + f": `{r['text'].replace('`', '')}`"
                for r in rows] + [""]
    folders = [row for row in moves if row["folder"]]
    if folders:
        out += ["## Every file inside the folders that move", ""]
        for row in folders:
            out += [f"### `{row['src']}/` ({len(row['files'])})", ""] + [f"- `{n}`" for n in row["files"]] + [""]
    body = {key: plan[key] for key in ("root", "plan_file", "moves", "hide", "create", "id")}
    out += ["## Data the apply command reads", "", "Do not edit. A changed plan is refused.", "",
            "```json librarian-plan", json.dumps(body, ensure_ascii=True), "```", ""]
    return "\n".join(out)


def preview(root: Path, out: Path | None = None) -> tuple[Path, dict]:
    root = say_path(root)
    default = root / ("docs/reports" if load_state(root).get("applied") else "reports") / "cleanup-preview.md"
    target = Path(out).expanduser().resolve() if out else default
    if os.path.lexists(target) and "```json librarian-plan" not in (read_text(target) or ""):
        raise Refused(f"{target} exists and is not an earlier preview. Choose another --out.")
    plan = build_plan(root, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(plan_text(plan, target), encoding="utf-8")
    return target, plan


# ---------------------------------------------------------------- apply and undo

def read_plan(path: Path) -> dict:
    text = read_text(path) or ""
    match = re.search(r"^```json librarian-plan\n(.*)\n```$", text, re.M)
    if not match:
        raise Refused(f"{path} is not a cleanup preview.")
    body = json.loads(match[1])
    if plan_id(body) != body.get("id"):
        raise Refused("The plan was changed after it was written. Make a new preview.")
    return body


def apply(root: Path, plan_file: Path, approve: str) -> Log | None:
    root = say_path(root)
    plan_file = Path(plan_file).expanduser().resolve()
    body = read_plan(plan_file)
    if body["root"] != str(root):
        raise Refused(f"That plan is for {body['root']}.")
    if approve != body["id"]:
        raise Refused(f"--approve {approve} does not match this plan ({body['id']}). Read the plan again.")
    problems = []
    for row in body["moves"]:
        source = root / row["src"]
        if row["src"] in NEVER_MOVE or "/" in row["src"]:
            problems.append(f"{row['src']} must never be moved")
        elif not os.path.lexists(source):
            problems.append(f"{row['src']} is gone")
        elif os.path.lexists(root / row["dst"]):
            problems.append(f"{row['dst']} already exists")
        elif fingerprint(source, plan_file)[0] != row["fp"] or holds_checkout(source):
            problems.append(f"{row['src']} changed since the plan")
    problems += [f"{name} is gone" for name in body["hide"] if not os.path.lexists(root / name)]
    if problems:
        raise Refused("Nothing was changed.\n" + "\n".join(f"- {p}" for p in problems) + "\nMake a new preview.")
    from . import docsite
    log = Log(root, "apply")
    for name in body["hide"]:
        path = root / name
        if not is_hidden(path):
            log.write(op="hide", path=name)
            set_hidden(path, True)
    for row in body["moves"]:
        log.move(row["src"], row["dst"])
    state = load_state(root)
    state["applied"] = True
    save_state(root, state)
    docsite.install(root, log)
    return log


def logs(root: Path) -> list[Path]:
    return sorted((root / HOME_DIR / "undo").glob("[0-9]*.jsonl"))


def undo(root: Path) -> tuple[list[str], str]:
    """Reverse the newest step log. Returns (what could not be put back, the log's name)."""
    root = say_path(root)
    waiting = logs(root)
    if not waiting:
        raise Refused("There is nothing to undo.")
    log = waiting[-1]
    steps = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    skipped = []
    state = load_state(root)
    whole = log.name.endswith("-apply.jsonl") and not any(p.name.endswith("-apply.jsonl") for p in waiting[:-1])
    if whole:
        # Pages made since are moved aside, never deleted, so that the folder returns to how it was.
        aside = root / HOME_DIR / "undone" / log.stem
        made = set(state.pop("generated", [])) | {s["path"] for s in steps if s["op"] == "create"}
        for rel in sorted(made):
            source = root / rel
            if os.path.lexists(source) and not rel.startswith(HOME_DIR + "/"):
                target = aside / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                os.rename(source, target)
        for folder in sorted({posixpath.dirname(r) for r in made}, key=len, reverse=True):
            while folder and folder != HOME_DIR:
                try:
                    (root / folder).rmdir()
                except OSError:
                    break
                folder = posixpath.dirname(folder)
    for step in reversed(steps):
        if step["op"] == "move":
            source, target = root / step["src"], root / step["dst"]
            if os.path.lexists(target) and not os.path.lexists(source):
                source.parent.mkdir(parents=True, exist_ok=True)
                os.rename(target, source)
            elif os.path.lexists(target) or not os.path.lexists(source):
                skipped.append(f"{step['dst']} -> {step['src']}")
        elif step["op"] == "hide":
            if os.path.lexists(root / step["path"]):
                set_hidden(root / step["path"], False)
        elif step["op"] == "mkdir":
            folder = root / step["path"]
            if folder.is_dir():
                finder = folder / ".DS_Store"
                if list(folder.iterdir()) == [finder]:
                    finder.unlink()
                try:
                    folder.rmdir()
                except OSError:
                    skipped.append(f"{step['path']}/ still holds files")
    if whole:
        state["applied"] = False
    os.rename(log, log.with_name(log.name + ".undone"))
    save_state(root, state)
    return skipped, log.name


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="librarian upkeep", description="Tidy one folder in place and look it up.")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--root", default=argparse.SUPPRESS, help="the folder (default: the current one)")
    parser.add_argument("--root", default=".", help="the folder (default: the current one)")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text):
        return sub.add_parser(name, help=help_text, parents=[shared])

    add("preview", "write the cleanup plan and change nothing else").add_argument("--out")
    p = add("apply", "carry out an approved plan")
    p.add_argument("plan")
    p.add_argument("--approve", required=True, help="the plan's id, shown in the plan")
    add("undo", "reverse the last apply or inbox move")
    add("refresh", "rebuild docs, pages, cards and the lookup index")
    for name, help_text, argument in (("toc", "list every section", None), ("find", "search sections", "words"),
                                      ("get", "show one section or file", "target"),
                                      ("context", "best sections for a question", "question")):
        p = add(name, help_text)
        if argument:
            p.add_argument(argument, nargs="+" if argument != "target" else None)
        else:
            p.add_argument("path", nargs="?")
        p.add_argument("--archived", action="store_true", help="include archived files, labelled historical")
        if name == "context":
            p.add_argument("--budget", type=int, default=2000, help="about how many tokens to return")
    args = parser.parse_args(argv)
    root = say_path(args.root)
    if args.command == "preview":
        target, plan = preview(root, args.out)
        print(f"Plan written: {target}\n{len(plan['moves'])} moves, {len(plan['hide'])} to hide, "
              f"{len(plan['create'])} new, {len(plan['held'])} left in place. Nothing else was changed.")
        return 0
    if args.command == "apply":
        apply(root, args.plan, args.approve)
        print("Done. To put everything back: " + command_line(root, "undo", "--root", quote(str(root))))
        return 0
    if args.command == "undo":
        skipped, name = undo(root)
        print(f"Undid {name}.")
        for item in skipped:
            print(f"Not put back: {item}")
        return 1 if skipped else 0
    if not load_state(root).get("applied"):
        raise Refused("This folder has not been tidied yet. Run `upkeep preview`, then apply the approved plan.")
    if args.command == "refresh":
        from . import docsite
        for line in docsite.refresh(root):
            print(line)
        return 0
    from . import lookup
    return lookup.run(root, args)


if __name__ == "__main__":
    sys.exit(main())
