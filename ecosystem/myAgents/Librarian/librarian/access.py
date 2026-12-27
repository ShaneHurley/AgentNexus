"""Descriptor-relative access to a single bound source tree."""
from contextlib import contextmanager
import hashlib
import os
import stat
from pathlib import Path

from .common import Error, require
from .config import MAX_INPUT, comparison, excluded, relative

# Hidden files that select a toolchain. They are hashed for test freshness and never indexed.
VERSION_FILES = frozenset({".python-version", ".node-version", ".nvmrc", ".ruby-version",
                           ".java-version", ".tool-versions", ".go-version", ".sdkmanrc"})
# Hidden files that configure a build or a test run. Hashed the same way, for the same purpose.
CONFIG_FILES = frozenset({".env", ".envrc", ".flaskenv", ".npmrc", ".yarnrc", ".yarnrc.yml", ".babelrc",
                          ".coveragerc", ".flake8", ".pylintrc", ".mocharc.json", ".mocharc.js",
                          ".mocharc.yml", ".eslintrc", ".eslintrc.json", ".eslintrc.js", ".prettierrc",
                          ".swiftlint.yml", ".dockerignore"})
DIRECTORY = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
FILE = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def is_environment_file(name):
    return name in VERSION_FILES or name in CONFIG_FILES or name.startswith(".env.")


def identity(st):
    return st.st_dev, st.st_ino


def signature(st):
    return *identity(st), st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink


def stat_signature(st):
    """Comparable filesystem metadata tuple for inexpensive dirty detection."""
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def metadata_changed(prior, st):
    """Return True if prior catalog metadata differs from live stat observation."""
    if not prior:
        return True
    prior_dev = prior["device"] if isinstance(prior, dict) or hasattr(prior, "keys") else prior[3]
    prior_ino = prior["inode"] if isinstance(prior, dict) or hasattr(prior, "keys") else prior[4]
    prior_mtime = prior["mtime_ns"] if isinstance(prior, dict) or hasattr(prior, "keys") else prior[5]
    prior_ctime = prior["ctime_ns"] if isinstance(prior, dict) or hasattr(prior, "keys") else prior[9]
    if (prior_dev, prior_ino, prior_mtime) != (st.st_dev, st.st_ino, st.st_mtime_ns):
        return True
    if prior_ctime not in (None, st.st_ctime_ns):
        return True
    prior_size = prior["size"] if isinstance(prior, dict) or (hasattr(prior, "keys") and "size" in prior.keys()) else None
    if prior_size is not None and prior_size != st.st_size:
        return True
    return False


class Source:
    def __init__(self, path, device, inode, exclude_prefixes=(), *, exclude_paths=(), exclude_identities=()):
        self.path = Path(path)
        self.binding = (device, inode)
        self.exclude_prefixes = tuple(comparison(path) for path in exclude_prefixes)
        self.exclude_paths = frozenset(comparison(path) for path in exclude_paths)
        self.exclude_identities = frozenset(tuple(item) for item in exclude_identities)
        # Set only while building a repository copy: opens listed hidden files such as .gitignore.
        self.also_allow = None

    def hidden(self, path, name):
        return excluded(name) and not (self.also_allow and self.also_allow(path))

    def set_managed_exclusions(self, *, exclude_prefixes=(), exclude_paths=(), exclude_identities=()):
        """Apply dynamic managed output/staging exclusions without altering policy prefixes."""
        if exclude_prefixes:
            combined = tuple(dict.fromkeys([*self.exclude_prefixes, *(comparison(p) for p in exclude_prefixes)]))
            self.exclude_prefixes = combined
        self.exclude_paths = frozenset(comparison(p) for p in exclude_paths)
        self.exclude_identities = frozenset(tuple(item) for item in exclude_identities)

    def suppressed(self, path):
        normalized = comparison(path)
        if normalized in self.exclude_paths:
            return True
        if not self.exclude_prefixes:
            return False
        return any(normalized == prefix or normalized.startswith(prefix + "/")
                   for prefix in self.exclude_prefixes)

    def __enter__(self):
        require(os.name == "posix" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"),
                "UNAVAILABLE", "Descriptor-relative access needs a supported POSIX system")
        fd = os.open(self.path.anchor, DIRECTORY)
        try:
            for part in self.path.parts[1:]:
                child = os.open(part, DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = child
            require(identity(os.fstat(fd)) == self.binding, "STALE", "Registered root identity changed")
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd
        return self

    def __exit__(self, *_):
        os.close(self.fd)

    def read_version(self, path):
        """Hash one allow-listed hidden file, which policy otherwise excludes. None for a folder."""
        parts = relative(path)
        require(is_environment_file(parts[-1]), "DENIED", "Path is excluded by policy")
        with self.parent(path, allow_leaf=True) as (fd, name):
            if stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                return None
            st, sha, _ = self._read(fd, name, False, 1024**2)
            return st, sha

    @contextmanager
    def parent(self, path, allow_leaf=False):
        parts = relative(path)
        require(not self.suppressed(path)
                and not any(self.hidden("/".join(parts[:i + 1]), p)
                            for i, p in enumerate(parts[:-1] if allow_leaf else parts)),
                "DENIED", "Path is excluded by policy")
        fd = os.dup(self.fd)
        try:
            for part in parts[:-1]:
                child = os.open(part, DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = child
                child_st = os.fstat(fd)
                require(child_st.st_dev == self.binding[0], "DENIED", "Mount crossing refused")
                require(identity(child_st) not in self.exclude_identities, "DENIED", "Path is excluded by policy")
            yield fd, parts[-1]
        finally:
            os.close(fd)

    def _read(self, fd, name, capture, limit):
        entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
        require(stat.S_ISREG(entry.st_mode) and entry.st_dev == self.binding[0],
                "DENIED", "Expected a regular file on the bound volume")
        require(entry.st_nlink == 1, "DENIED", "Hard-linked sources are excluded")
        require(entry.st_size <= limit, "UNAVAILABLE", "File exceeds the byte limit")
        with os.fdopen(os.open(name, FILE, dir_fd=fd), "rb") as stream:
            opened = os.fstat(stream.fileno())
            require(signature(opened) == signature(entry), "STALE", "Source changed during open")
            chunks = [] if capture else None
            hasher = hashlib.sha256()
            count = 0
            while block := stream.read(1024**2):
                count += len(block)
                require(count <= limit, "UNAVAILABLE", "File exceeds the byte limit")
                hasher.update(block)
                if capture:
                    chunks.append(block)
            final = os.fstat(stream.fileno())
            named = os.stat(name, dir_fd=fd, follow_symlinks=False)
            require(signature(named) == signature(final) == signature(entry) and count == final.st_size,
                    "STALE", "Source changed during read")
        return final, hasher.hexdigest(), b"".join(chunks) if capture else None

    def read(self, path, capture=False, limit=MAX_INPUT):
        for attempt in range(3):
            try:
                with self.parent(path) as (fd, name):
                    result = self._read(fd, name, capture, limit)
                with self.parent(path) as (fd, name):
                    current = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    require(signature(current) == signature(result[0]),
                            "STALE", "Source path changed during read")
                return result
            except Error as error:
                if error.code != "STALE" or attempt == 2:
                    raise

    def walk(self, *, root="", include=None, skip_repositories=False):
        """Yield path, observation, inventory override. An unreadable prefix is explicit."""
        def visit(fd, prefix, depth):
            try:
                names = sorted(os.listdir(fd))
            except OSError:
                yield prefix, None, "unreadable-subtree"
                return
            for name in names:
                path = f"{prefix}/{name}" if prefix else name
                try:
                    relative(path)
                except Error:
                    yield path, None, "unsafe-name"
                    continue
                if include is not None and not include(path):
                    continue
                if self.hidden(path, name) or self.suppressed(path):
                    yield path, None, "excluded"
                    continue
                try:
                    st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if identity(st) in self.exclude_identities:
                        yield path, None, "excluded"
                        continue
                    if stat.S_ISDIR(st.st_mode) and st.st_dev == self.binding[0] and depth < 64:
                        child = os.open(name, DIRECTORY, dir_fd=fd)
                        try:
                            if identity(os.fstat(child)) == identity(st):
                                if skip_repositories and ".git" in os.listdir(child):
                                    yield path, None, "excluded"
                                else:
                                    yield from visit(child, path, depth + 1)
                            else:
                                yield path, None, "unreadable-subtree"
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(st.st_mode) and st.st_dev == self.binding[0] and st.st_nlink == 1:
                        yield path, st, None
                    else:
                        yield path, st, "excluded"
                except OSError:
                    yield path, None, "unreadable-subtree"
        if root and root != ".":
            with self.parent(root + "/probe") as (fd, _):
                yield from visit(fd, root, len(relative(root)))
        else:
            yield from visit(self.fd, "", 0)
