"""Zero-dependency APFS non-hydration guard for Python 3.12 on macOS.

Prevents accidental materialization (download/hydration) of iCloud Drive or
other dataless APFS files on the current thread via ``setiopolicy_np``.
On non-darwin platforms or when the required libc symbols are unavailable,
``no_dataless_hydration`` degrades to a safe no-op.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import ctypes
import ctypes.util
import errno
import sys
from typing import Any

SF_DATALESS: int = 0x40000000
IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES: int = 3
IOPOL_SCOPE_THREAD: int = 1
IOPOL_MATERIALIZE_DATALESS_FILES_OFF: int = 1


def is_dataless(st: Any) -> bool:
    """Return True if a stat result has the APFS SF_DATALESS flag set."""
    return bool(getattr(st, "st_flags", 0) & SF_DATALESS)


def is_not_downloaded_error(exc: OSError) -> bool:
    """Return True if *exc* indicates a dataless file could not be hydrated."""
    return exc.errno == errno.EDEADLK


def _load_iopolicies() -> tuple[Any, Any] | None:
    """Return ``(getiopolicy_np, setiopolicy_np)`` from libc on darwin, else None."""
    if sys.platform != "darwin":
        return None

    libc_name = ctypes.util.find_library("c") or "libc.dylib"
    try:
        libc = ctypes.CDLL(libc_name, use_errno=True)
    except OSError:
        return None

    get_fn = getattr(libc, "getiopolicy_np", None)
    set_fn = getattr(libc, "setiopolicy_np", None)
    if get_fn is None or set_fn is None:
        return None

    get_fn.argtypes = [ctypes.c_int, ctypes.c_int]
    get_fn.restype = ctypes.c_int
    set_fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
    set_fn.restype = ctypes.c_int
    return get_fn, set_fn


@contextmanager
def no_dataless_hydration() -> Iterator[None]:
    """Disable VFS materialization of dataless APFS files on the current thread.

    Restores the thread's previous IO policy on exit. Safe no-op on non-darwin
    platforms or when ``getiopolicy_np`` / ``setiopolicy_np`` are unavailable.
    """
    fns = _load_iopolicies()
    if fns is None:
        yield
        return

    get_fn, set_fn = fns
    prev = get_fn(IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES, IOPOL_SCOPE_THREAD)
    changed = False
    if prev != -1:
        res = set_fn(
            IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES,
            IOPOL_SCOPE_THREAD,
            IOPOL_MATERIALIZE_DATALESS_FILES_OFF,
        )
        changed = res == 0
    try:
        yield
    finally:
        if changed:
            set_fn(
                IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES,
                IOPOL_SCOPE_THREAD,
                prev,
            )
