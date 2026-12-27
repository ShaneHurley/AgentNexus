"""macOS kernel restrictions for parser workers. Separate from, and beneath, any Python audit hook."""
import ctypes
import os
import sys


def confine(read_paths=()) -> bool:
    """Deny this process everything except its open pipes and reading `read_paths`.

    No network, child processes or file writes, and no other file reads. Irreversible.
    Returns False where the platform has no sandbox; raises if macOS refuses to apply it.
    """
    if sys.platform != "darwin":
        return False
    rules = ['(version 1)', '(deny default)', '(allow sysctl-read)']
    for path in read_paths:
        real = os.path.realpath(path).replace('\\', '\\\\').replace('"', '\\"')
        rules.append(f'(allow file-read* (subpath "{real}"))')
    library = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    error = ctypes.c_char_p()
    if library.sandbox_init("".join(rules).encode(), ctypes.c_uint64(0), ctypes.byref(error)):
        raise OSError("Could not apply the parser sandbox")
    return True
