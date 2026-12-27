"""Extract the distributable and verify two independent deployments."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from package_release import KIT, TOP, archive, tree_sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path, default=KIT / "reports/clean-install.json")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="nexus-clean-") as temp:
        base = Path(temp).resolve()
        first = base / "Project Alpha"
        second = base / "Project Beta"
        first.mkdir()
        second.mkdir()
        archive_file = args.archive.absolute() if args.archive else base / "source.zip"
        if not args.archive:
            archive(archive_file, include_reports=False)
        with ZipFile(archive_file) as zipped:
            assert zipped.testzip() is None
            for member in zipped.infolist():
                parts = Path(member.filename).parts
                mode = member.external_attr >> 16
                if member.filename.startswith("/") or ".." in parts or (mode & 0o170000) == 0o120000:
                    raise SystemExit(f"unsafe archive member: {member.filename}")
        subprocess.run(["unzip", "-q", archive_file, "-d", first / "portable kit"], check=True)
        kit = first / "portable kit" / TOP
        assert os.access(kit / "librarian.sh", os.X_OK)
        for line in kit.joinpath("SHA256SUMS").read_text().splitlines():
            expected, name = line.split("  ", 1)
            assert hashlib.sha256((kit / name).read_bytes()).hexdigest() == expected
        paths = {first / "notes.md": b"# Alpha project\nquartzneedle\n",
                 first / ".env": b"PASSWORD=notindexedcanary\n",
                 second / "build.ts": b"// Beta project\nexport const betaword = 12;\n"}
        for path, content in paths.items():
            path.write_bytes(content)
        home = base / "private home"
        home.mkdir(mode=0o700)
        env = dict(os.environ, LIBRARIAN_HOME=str(base / "private_state"), HOME=str(home))
        for key in ("TIKTOKEN_CACHE_DIR", "PYTHONPATH", "PYTHONHOME"):
            env.pop(key, None)
        last = []

        def run(*command, codes=(0,), timeout=150):
            completed = subprocess.run(command, cwd=kit, env=env, capture_output=True,
                                       text=True, timeout=timeout)
            if completed.returncode not in codes:
                print(completed.stdout + completed.stderr, file=sys.stderr)
                raise RuntimeError(f"Clean install step failed with exit {completed.returncode}")
            last.append({"command": [str(piece).replace(str(base), "<fixture>") for piece in command],
                         "exit": completed.returncode})
            return completed.stdout

        run(sys.executable, "scripts/deploy.py", first, "--name", "alpha", "--scan", "--tokens", "--demo")
        run(sys.executable, "scripts/deploy.py", second, "--name", "beta", "--scan")
        mcp_config = run(sys.executable, "scripts/deploy.py", second, "--name", "beta", "--mcp-config")
        assert json.loads(mcp_config)["mcpServers"]["nexus-librarian"]["command"] == str(kit / ".venv/bin/python")
        launcher = kit / "librarian.sh"
        for term, name, count in (("quartzneedle", "alpha", 1), ("quartzneedle", "beta", 0),
                                  ("betaword", "beta", 1), ("notindexedcanary", "alpha", 0),
                                  ("adversarial", "alpha", 0)):
            stdout = run(launcher, "search", term, "--workspace", name, "--json")
            assert len(json.loads(stdout)["data"]["hits"]) == count
        run(launcher, "context", "--workspace", "beta", "--task", "betaword", "--recipe", "reuse",
            "--meter", "tokens", "--budget", "1024", "--json", codes=(0, 7))
        run(kit / ".venv/bin/python", "scripts/verify_release.py", "--runtime-only")
        override = base / "explicit-tokenizer"
        env["TIKTOKEN_CACHE_DIR"] = str(override)
        run(sys.executable, "scripts/deploy.py", "--tokens")
        assert len(list(override.iterdir())) == 1
        run("sh", launcher, "doctor", "--json")
        env.pop("TIKTOKEN_CACHE_DIR")
        shared = base / "shared tools"
        subprocess.run(["unzip", "-q", archive_file, "-d", shared], check=True)
        shared_kit = shared / TOP
        run(sys.executable, shared_kit / "scripts/deploy.py", second, "--name", "beta", "--scan")
        run(shared_kit / "librarian.sh", "search", "betaword", "--workspace", "beta", "--json")
        assert all(path.read_bytes() == content for path, content in paths.items())
        result = {"passed": True, "installed_from_zip": True, "contents_checked": True,
                  "extraction_path_contains_spaces": True, "vendored_kit_excluded": True, "independent_workspaces": 2,
                  "original_sources_preserved": True, "token_vocabulary_verified": True,
                  "stdio_round_trip": True, "unmodified_acceptance_passed": True,
                  "source_tree_sha256": tree_sha256(kit),
                  # A temporary build has no lasting identity, so only a supplied ZIP is recorded.
                  "archive_sha256": hashlib.sha256(archive_file.read_bytes()).hexdigest() if args.archive else None,
                  "archive_name": archive_file.name if args.archive else None,
                  "clean_default_cache": True, "operations": last}
        args.output.write_text(json.dumps(result, indent=2) + "\n")
        print("Clean ZIP install passed on two roots with cross-workspace exclusions verified.")


if __name__ == "__main__":
    main()
