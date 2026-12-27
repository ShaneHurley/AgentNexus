"""Private parser subprocess for explicitly trusted PDF and DOCX inputs."""
import io
import json
import os
from pathlib import Path
import resource
import sys
import zipfile

from .confine import confine
from .text import OUTPUT, spans

MAX_ARCHIVE = 100 * 1024**2
_DISALLOWED_DOCX_SUFFIXES = (".bin", ".exe", ".dll", ".js", ".vbs", ".vbe", ".ps1", ".bat", ".cmd")
_DISALLOWED_DOCX_PARTS = ("vbaproject", "vbadata", "activex/")
_DISALLOWED_PDF_KEYS = ("/JavaScript", "/JS", "/Launch", "/RichMedia")


_PDF_WALK_LIMIT = 50_000
_PDF_SKIP_KEYS = {"/Parent", "/P", "/Prev", "/Dest", "/Thread", "/StructParent"}


def _walk_pdf(start, seen, budget):
    """True when any reachable object (actions, /Next chains, annotations) carries active content."""
    stack = [start]
    while stack:
        node = stack.pop()
        if hasattr(node, "get_object"):
            ident = getattr(node, "idnum", None)
            if ident is not None:
                if ident in seen:
                    continue
                seen.add(ident)
            node = node.get_object()
        budget[0] -= 1
        if budget[0] < 0:
            return True  # too large or cyclic to inspect safely
        if isinstance(node, dict):
            for key, value in node.items():
                if key in _DISALLOWED_PDF_KEYS:
                    return True
                if key in _PDF_SKIP_KEYS:
                    continue
                if key == "/S" and str(value) in ("/JavaScript", "/Launch", "/RichMedia", "/ImportData", "/SubmitForm"):
                    return True
                stack.append(value)
        elif isinstance(node, (list, tuple)):
            stack.extend(node)
    return False


def _pdf_has_active_content(source) -> bool:
    try:
        seen, budget = set(), [_PDF_WALK_LIMIT]
        root = source.trailer.get("/Root")
        if root is None:
            return False
        root_obj = root.get_object() if hasattr(root, "get_object") else root
        # Everything reachable from the catalog except the page tree (walked page by page below).
        for key, value in root_obj.items():
            if key in _DISALLOWED_PDF_KEYS:
                return True
            if key in ("/Pages", "/Parent"):
                continue
            if _walk_pdf(value, seen, budget):
                return True
        for page in source.pages:
            if _walk_pdf(page, seen, budget):  # includes /AA, /Annots and their /A /Next chains
                return True
    except Exception:
        return True
    return False


def office(raw, suffix):
    if suffix == ".pdf":
        from pypdf import PdfReader

        source = PdfReader(io.BytesIO(raw), strict=True)
        if source.is_encrypted:
            raise ValueError("encrypted")
        if _pdf_has_active_content(source):
            raise ValueError("macro-or-script-disallowed")
        for index, page in enumerate(source.pages, 1):
            yield from spans(page.extract_text() or "", {"kind": "page", "page": index})
        return
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if (len(entries) > 1024 or len({entry.filename for entry in entries}) != len(entries)
                or sum(e.file_size for e in entries) > MAX_ARCHIVE
                or any(e.flag_bits & 1 or e.file_size > 20 * 1024**2
                       or e.file_size > 250 * max(1, e.compress_size)
                       or e.filename.startswith(("/", "\\")) or "\\" in e.filename
                       or ".." in e.filename.split("/")
                       for e in entries)):
            raise ValueError("archive-limit")
        # Count real decompressed bytes; headers can lie.
        total = 0
        for entry in entries:
            with archive.open(entry) as stream:
                while block := stream.read(1024 ** 2):
                    total += len(block)
                    if total > MAX_ARCHIVE:
                        raise ValueError("archive-limit")
        for entry in entries:
            lowered = entry.filename.lower()
            if any(part in lowered for part in _DISALLOWED_DOCX_PARTS) or lowered.endswith(_DISALLOWED_DOCX_SUFFIXES):
                raise ValueError("macro-or-script-disallowed")
    doc = Document(io.BytesIO(raw))
    paragraph, table = 0, 0
    for child in doc.iter_inner_content():
        if isinstance(child, Paragraph):
            paragraph += 1
            yield from spans(child.text, {"kind": "paragraph", "paragraph": paragraph})
        elif isinstance(child, Table):
            table += 1
            for row_index, row in enumerate(child.rows, 1):
                for col_index, cell in enumerate(row.cells, 1):
                    yield from spans(cell.text, {"kind": "cell", "table": table,
                                                "row": row_index, "column": col_index})


_DENIED_EVENTS = {"os.system", "os.posix_spawn", "os.fork", "os.forkpty", "os.fork_exec",
                  "ctypes.dlopen", "ctypes.dlsym", "ctypes.call_function", "ctypes.cdata", "os.kill",
                  "os.killpg", "os.remove", "os.rename", "os.replace", "os.rmdir", "os.mkdir",
                  "os.symlink", "os.link", "shutil.rmtree", "shutil.copyfile", "shutil.move"}
_WRITE_FLAGS = (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC)


def deny_dispatch(event, arguments):
    if (event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.posix_spawn"))
            or event in _DENIED_EVENTS):
        raise PermissionError("External dispatch is disabled for parser workers")
    if event == "open":
        mode, flags = (arguments[1] if len(arguments) > 1 else None), (arguments[2] if len(arguments) > 2 else None)
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & _WRITE_FLAGS):
            raise PermissionError("Parser workers cannot write files")


def main():
    # Process and archive limits complement the trusted-source opt-in.
    resource.setrlimit(resource.RLIMIT_CPU, (55, 60))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if os.uname().sysname != "Darwin":
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2, 768 * 1024**2))
    sys.dont_write_bytecode = True
    # Import the parsers before the hook goes on so imports are not blocked, then lock down.
    import pypdf  # noqa: F401
    import docx  # noqa: F401
    # The kernel rule holds even if code avoids the Python hook. Parsers may still load themselves.
    confine([sys.prefix, sys.base_prefix, str(Path(__file__).resolve().parents[2])])
    sys.addaudithook(deny_dispatch)
    raw = sys.stdin.buffer.read(MAX_ARCHIVE + 1)
    size = 0
    chunks = []
    try:
        if len(raw) > MAX_ARCHIVE:
            raise ValueError("input-limit")
        for item in office(raw, sys.argv[1]):
            size += len(item[1].encode("utf-8"))
            if size > OUTPUT or len(chunks) >= 100_000:
                raise ValueError("output-limit")
            chunks.append(item)
        result = {"chunks": chunks, "reason": None if chunks else "no-extractable-text"}
    except Exception as error:
        safe = {"archive-limit", "input-limit", "output-limit", "encrypted", "macro-or-script-disallowed"}
        result = {"reason": str(error) if isinstance(error, ValueError) and str(error) in safe
                  else "malformed-document", "chunks": []}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
