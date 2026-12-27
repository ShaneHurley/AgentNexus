"""Local policy and path validation."""
import os
import re
import stat
import unicodedata
from pathlib import Path

from .common import require

NAME = re.compile(r"[a-z][a-z0-9_-]{0,47}\Z")
PARSER = "1"
MAX_INPUT = 100 * 1024**2
INBOX = "docs/inbox"
OMIT = {"node_modules", "build", "dist", "vendor", "__pycache__", "target",
        "coverage", "secrets", "credentials", "id_rsa", "id_ed25519"}
SECRET_SUFFIX = {".pem", ".key", ".p12", ".pfx", ".kdbx", ".jks"}
SECRET_NAMES = re.compile(r"(^|[._-])(credentials?|secrets?|private[_-]?key)([._-]|$)")
SECRET_STEMS = re.compile(r"(^|[._-])(api[_-]?key|auth[_-]?token|access[_-]?token|passwd)([._-]|$)")
SURFACES = ("local", "mcp", "export", "docs", "logs")
REDACTION_MODES = ("strict", "standard")
DEFAULT = {"network": False, "moves": False, "models": False, "watch": False,
           "retain_mib": 0, "trusted_office": False, "filing_rules": {}, "exclude_prefixes": []}
PRIVACY_DEFAULTS = {
    "retain_history": False,
    "allow_forget": False,
    "redaction_mode": "strict",
    "redact_surfaces": list(SURFACES),
    "allow_canary_names": False,
    "office_timeout_s": 60,
    "office_max_bytes": MAX_INPUT,
    "canaries": [],
}


def workspace_name(name):
    require(isinstance(name, str) and NAME.fullmatch(name), "INVALID", "Invalid workspace name")
    return name


def privacy_policy(policy=None):
    """Return normalized privacy & retention settings with safe fail-closed defaults."""
    base = dict(PRIVACY_DEFAULTS)
    if isinstance(policy, dict) and isinstance(policy.get("privacy"), dict):
        custom = policy["privacy"]
        for key in ("retain_history", "allow_forget", "allow_canary_names"):
            if key in custom:
                base[key] = bool(custom[key])
        if custom.get("redaction_mode") in REDACTION_MODES:
            base["redaction_mode"] = custom["redaction_mode"]
        if isinstance(custom.get("redact_surfaces"), (list, tuple)):
            base["redact_surfaces"] = [s for s in custom["redact_surfaces"] if s in SURFACES]
        if isinstance(custom.get("office_timeout_s"), int) and 1 <= custom["office_timeout_s"] <= 60:
            base["office_timeout_s"] = custom["office_timeout_s"]
        if isinstance(custom.get("office_max_bytes"), int) and 1 <= custom["office_max_bytes"] <= MAX_INPUT:
            base["office_max_bytes"] = custom["office_max_bytes"]
        if isinstance(custom.get("canaries"), (list, tuple)):
            base["canaries"] = [c for c in custom["canaries"] if isinstance(c, str) and c]
    return base


def retention_policy(policy=None):
    """Return explicit retention and forget posture for a workspace policy."""
    priv = privacy_policy(policy)
    retain_mib = policy.get("retain_mib", 0) if isinstance(policy, dict) else 0
    return {
        "retain_mib": retain_mib,
        "retain_history": priv["retain_history"],
        "allow_forget": priv["allow_forget"],
    }


def policy_for(retain_mib=0, trusted_office=False, filing_rules=None, watch=False, exclude_prefixes=None,
               *, retain_history=None, allow_forget=None, redaction_mode=None, canaries=None):
    require(type(retain_mib) is int and 0 <= retain_mib <= 4096,
            "INVALID", "Snapshot quota must be between 0 and 4096 MiB")
    require(type(watch) is bool and type(trusted_office) is bool, "INVALID", "Invalid policy flags")
    rules = filing_rules or {}
    require(isinstance(rules, dict) and len(rules) <= 25, "INVALID", "Invalid filing rules")
    for project, target in rules.items():
        workspace_name(project)
        components = relative(target)
        require(target.startswith(INBOX + "/") and not any(excluded(p) for p in components),
                "DENIED", "Filing destinations must be in the inbox")
    prefixes = sorted(set(exclude_prefixes or ()))
    require(len(prefixes) <= 25, "INVALID", "Too many excluded subtrees")
    for path in prefixes:
        relative(path)
    result = dict(DEFAULT, exclude_prefixes=prefixes, retain_mib=retain_mib, trusted_office=trusted_office,
                  filing_rules=rules, watch=watch)
    if any(val is not None for val in (retain_history, allow_forget, redaction_mode, canaries)):
        priv = dict(PRIVACY_DEFAULTS)
        if retain_history is not None:
            require(type(retain_history) is bool, "INVALID", "Invalid retain_history flag")
            priv["retain_history"] = retain_history
        if allow_forget is not None:
            require(type(allow_forget) is bool, "INVALID", "Invalid allow_forget flag")
            priv["allow_forget"] = allow_forget
        if redaction_mode is not None:
            require(redaction_mode in REDACTION_MODES, "INVALID", "Invalid redaction_mode")
            priv["redaction_mode"] = redaction_mode
        if canaries is not None:
            require(isinstance(canaries, (list, tuple)) and len(canaries) <= 50
                    and all(isinstance(c, str) and 4 <= len(c) <= 256 for c in canaries),
                    "INVALID", "Invalid canary filter list")
            priv["canaries"] = list(dict.fromkeys(canaries))
        result["privacy"] = priv
    return result


def absolute(value, create=False):
    supplied = Path(value).expanduser()
    require(".." not in supplied.parts, "DENIED", "Parent traversal in path")
    absolute_path = supplied.absolute()
    current = Path(absolute_path.anchor)
    for part in absolute_path.parts[1:]:
        current /= part
        try:
            observed = current.lstat()
        except FileNotFoundError:
            if create:
                try:
                    current.mkdir(mode=0o700)
                except FileExistsError:
                    pass
                observed = current.lstat()
            else:
                raise
        require(stat.S_ISDIR(observed.st_mode) and not current.is_symlink(),
                "DENIED", "Expected a directory without symlink components")
    return absolute_path


def state_path():
    return Path(os.environ.get("LIBRARIAN_HOME") or (
        Path.home() / ("Library/Application Support/NexusLibrarian" if os.uname().sysname == "Darwin"
                       else ".local/state/nexus-librarian"))).expanduser().absolute()


def private_dir(path):
    result = absolute(path, create=True)
    observed = result.stat()
    require(observed.st_uid == os.geteuid() and not stat.S_IMODE(observed.st_mode) & 0o077,
            "DENIED", "Librarian state directories must be owned by you and use mode 0700")
    return result


def relative(path):
    require(isinstance(path, str) and 0 < len(path) <= 4096
            and not any(ord(ch) < 32 or ord(ch) == 127 or 0xd800 <= ord(ch) <= 0xdfff
                        or ch == "\\" for ch in path), "DENIED", "Unsafe relative path")
    parts = path.split("/")
    require(len(parts) <= 65 and all(p not in ("", ".", "..") for p in parts),
            "DENIED", "Unsafe relative path")
    return parts


def comparison(path):
    return unicodedata.normalize("NFC", path).casefold()


def excluded(name):
    name = comparison(name)
    return (name.startswith(".") or name in OMIT or bool(SECRET_NAMES.search(name))
            or Path(name).suffix in SECRET_SUFFIX)


# Hidden files a public repository normally carries. They configure tools and hold no credentials
# by convention; their content is still checked before a copy is published.
PUBLIC_DOTFILES = {".gitignore", ".gitattributes", ".gitmodules", ".gitkeep", ".keep", ".editorconfig",
                   ".dockerignore", ".python-version", ".node-version", ".nvmrc", ".ruby-version",
                   ".java-version", ".tool-versions", ".go-version", ".env.example", ".env.sample",
                   ".env.template", ".babelrc", ".coveragerc", ".flake8", ".pylintrc", ".eslintignore",
                   ".prettierignore", ".pre-commit-config.yaml", ".swiftlint.yml", ".clang-format",
                   ".clang-tidy", ".rustfmt.toml", ".npmignore", ".browserslistrc", ".nojekyll",
                   ".readthedocs.yaml", ".readthedocs.yml", ".swift-version", ".swift-format",
                   ".metadata", ".gitlab-ci.yml", ".travis.yml"}
PUBLIC_DOT_PREFIXES = (".eslintrc", ".prettierrc", ".stylelintrc", ".markdownlint", ".mocharc")
PUBLIC_DOT_DIRS = {".github"}


def _secret_name(name):
    name = comparison(name)
    return (bool(SECRET_NAMES.search(name)) or bool(SECRET_STEMS.search(name))
            or Path(name).suffix in SECRET_SUFFIX or name in {"id_rsa", "id_ed25519"}
            or name == ".env" or (name.startswith(".env.") and name not in PUBLIC_DOTFILES))


_TEMPLATE = re.compile(r"\.(example|sample|template)(\.|$)")


def _template_name(name):
    """"secrets.example.h" shows which settings to fill in. Its content is still checked."""
    name = comparison(name)
    return bool(_TEMPLATE.search(name)) and Path(name).suffix not in SECRET_SUFFIX and not name.startswith(".env")


def copyable_path(path, include=()):
    """True if a repository copy may carry this path although the catalog leaves it out."""
    parts = path.split("/")
    template = _template_name(parts[-1])
    if any(_secret_name(part) for part in (parts[:-1] if template else parts)):
        return False
    if any(path == item or path.startswith(item + "/") for item in include):
        return ".git" not in parts
    for index, part in enumerate(parts):
        name = comparison(part)
        if not excluded(part):
            continue
        leaf = index == len(parts) - 1
        if leaf and template:
            continue
        if name in PUBLIC_DOT_DIRS or (
                leaf and (name in PUBLIC_DOTFILES or name.startswith(PUBLIC_DOT_PREFIXES))):
            continue
        return False
    return True


def exclusion_reason(path):
    """Why a path is left out, in words an owner can act on."""
    name = comparison(path.rsplit("/", 1)[-1])
    if _secret_name(name):
        return "possible_credentials"
    if name == ".git":
        return "git_history"
    if name in OMIT:
        return "build_output_or_dependency"
    if name.startswith("."):
        return "hidden_file"
    return "excluded_by_workspace_policy"


def is_secret_path(path):
    """Return True if any relative component of path matches excluded/secret rules."""
    parts = relative(path)
    for part in parts:
        norm = comparison(part)
        if excluded(part) or SECRET_STEMS.search(norm):
            return True
    return False
