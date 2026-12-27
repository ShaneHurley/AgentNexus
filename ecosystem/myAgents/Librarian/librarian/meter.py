"""Exact token measurement from the verified local vocabulary."""
import base64
from functools import lru_cache
from importlib.metadata import version
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from .common import Error, digest, packed, require
from .config import private_dir, state_path

URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
EXPECTED = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
PATTERN = r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s"
SPECIAL = {"<|endoftext|>": 100257, "<|fim_prefix|>": 100258,
           "<|fim_middle|>": 100259, "<|fim_suffix|>": 100260, "<|endofprompt|>": 100276}


def vocabulary_path():
    cache = os.getenv("TIKTOKEN_CACHE_DIR")
    default = Path.home() / ".cache" / "nexus-librarian" / "tokenizer"
    return (Path(cache).expanduser().absolute() if cache else default) / EXPECTED


@lru_cache(maxsize=1)
def encoding(raw):
    try:
        import tiktoken
    except ImportError:
        raise Error("UNAVAILABLE", "Tokenizer runtime is unavailable") from None

    ranks = {}
    try:
        for row in raw.splitlines():
            encoded, rank = row.split()
            ranks[base64.b64decode(encoded, validate=True)] = int(rank)
        return tiktoken.Encoding(name="cl100k_base", pat_str=PATTERN, mergeable_ranks=ranks,
                                 special_tokens=SPECIAL)
    except (ValueError, KeyError, TypeError):
        raise Error("UNAVAILABLE", "Tokenizer vocabulary could not be decoded") from None


def meter_for(name):
    """Return (meter_metadata, size_fn). Never substitutes bytes when tokens are requested."""
    require(name in ("bytes", "tokens"), "INVALID", "Unknown size meter")
    if name == "bytes":
        return {"kind": name}, lambda data: len(packed(data).encode("utf-8"))
    path = vocabulary_path()
    require(path.is_file() and not path.is_symlink(), "UNAVAILABLE", "Local cl100k_base vocabulary is missing")
    try:
        with path.open("rb") as handle:
            raw = handle.read(2 * 1024**2)
    except OSError:
        raise Error("UNAVAILABLE", "Cannot read local cl100k_base vocabulary") from None
    require(digest(raw) == EXPECTED, "UNAVAILABLE", "Tokenizer vocabulary checksum mismatch")
    model = encoding(raw)
    try:
        tiktoken_version = version("tiktoken")
    except Exception:
        tiktoken_version = "unknown"
    return {"kind": name, "encoding": model.name, "version": tiktoken_version,
            "sha256": EXPECTED}, lambda data: len(model.encode_ordinary(packed(data)))


def measure(data, name="bytes"):
    """Measure serialized packet size under the requested meter."""
    meta, size_fn = meter_for(name)
    return meta, size_fn(data)


def preload():
    """Only setup invokes the public artifact download."""
    file = vocabulary_path()
    root = state_path().resolve()
    require(not file.resolve().is_relative_to(root), "DENIED", "Tokenizer cache overlaps state")
    private_dir(file.parent)
    require(not file.is_symlink(), "DENIED", "Unsafe tokenizer cache entry")
    if file.is_file() and digest(file.read_bytes()) == EXPECTED:
        return
    with urlopen(URL, timeout=30) as response:
        raw = response.read(2 * 1024**2)
    require(digest(raw) == EXPECTED, "UNAVAILABLE", "Tokenizer vocabulary checksum mismatch")
    with NamedTemporaryFile(dir=file.parent, delete=False) as stage:
        stage.write(raw)
        stage.flush()
        os.fsync(stage.fileno())
    os.replace(stage.name, file)
