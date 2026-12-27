"""Build a portable source ZIP with deterministic paths and file hashes."""
import argparse
import hashlib
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

KIT = Path(__file__).resolve().parents[1]
TOP = "nexus-librarian"
ROOT_FILES = {"README.md", "pyproject.toml", "requirements.lock", "librarian.sh", ".gitignore", "agents", "check-agents.sh"}
CURRENT_EVIDENCE = {"RELEASE.md", "acceptance.log", "fixture.log", "demo.log", "client-demo.log",
                    "regression.log", "round-3.log", "round-5.log", "round-8.log", "clean-install.json",
                    "evaluation.json", "verification.json", "heldout.json", "upgrade.json",
                    "migration_proof.json", "round6-probes.json", "round8-probes.json", "round-4-repro.json"}
SOURCE_FOLDERS = {"librarian", "tests", "scripts", "docs", "native", "review", "checks", "oversight", "engine", "components", "registry", "examples"}


def source_files(root=KIT):
    entries = [root / name for name in ROOT_FILES]
    for directory in SOURCE_FOLDERS:
        for path in (root / directory).rglob("*"):
            if (path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts
                    and path.suffix in (".py", ".sql", ".c", ".md", ".toml", ".txt", ".json", "")
                    and len(path.relative_to(root).parts) < 6
                    and "vocab" not in path.parts):
                entries.append(path)
    return sorted(entries)


def tree_sha256(root=KIT):
    data = "".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root).as_posix()}\n"
                   for path in source_files(root) if path.relative_to(root).as_posix() not in
                   ("docs/project/BUILD_STATUS.md", "docs/project/NEXT_STEPS.md"))
    return hashlib.sha256(data.encode()).hexdigest()


def archive(destination, include_reports=True):
    files = source_files()
    if include_reports:
        files.extend(KIT / "review/reports" / name for name in sorted(CURRENT_EVIDENCE)
                     if (KIT / "review/reports" / name).is_file())
    if any(path.is_symlink() for path in files):
        raise ValueError("Release inputs must be regular files")
    with NamedTemporaryFile(prefix=".nexus-release-", dir=destination.parent, delete=False) as pending:
        stage = Path(pending.name)
    try:
        with ZipFile(stage, "w", compression=ZIP_DEFLATED, compresslevel=9) as zipped:
            manifest = []
            for path in sorted(files):
                rel = path.relative_to(KIT).as_posix()
                raw = path.read_bytes()
                item = ZipInfo(f"{TOP}/{rel}", date_time=(2026, 12, 16, 0, 0, 0))
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | (0o755 if rel == "librarian.sh" else 0o644)) << 16
                zipped.writestr(item, raw, compress_type=ZIP_DEFLATED, compresslevel=9)
                manifest.append(f"{hashlib.sha256(raw).hexdigest()}  {rel}")
            item = ZipInfo(f"{TOP}/SHA256SUMS", date_time=(2026, 12, 16, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            zipped.writestr(item, "\n".join(manifest) + "\n", compress_type=ZIP_DEFLATED)
        with ZipFile(stage) as result:
            if result.testzip():
                raise RuntimeError("ZIP CRC verification failed")
        stage.chmod(0o644)
        stage.replace(destination)
    finally:
        stage.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--without-reports", action="store_true")
    args = parser.parse_args()
    archive(args.output.absolute(), include_reports=not args.without_reports)
    print(f"Packaged {args.output.absolute()}")


if __name__ == "__main__":
    main()
