"""Set up a private, pinned environment and optionally bind a project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

KIT = Path(__file__).resolve().parents[1]


def manifest_hash():
    result = hashlib.sha256()
    for file in [KIT / "requirements.lock", KIT / "pyproject.toml",
                 *sorted((KIT / "librarian").rglob("*.py")),
                 *sorted((KIT / "librarian/migrations").glob("*.sql"))]:
        result.update(file.relative_to(KIT).as_posix().encode())
        result.update(file.read_bytes())
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", help="Existing project folder to register")
    parser.add_argument("--name", help="Stable workspace identifier")
    parser.add_argument("--scan", action="store_true", help="Index the registered folder after setup")
    parser.add_argument("--demo", action="store_true", help="Run the disposable relay demo")
    parser.add_argument("--trusted-office", action="store_true", help="Enable parsing for trusted PDF and DOCX sources")
    parser.add_argument("--tokens", action="store_true", help="Preload the pinned token vocabulary during setup")
    parser.add_argument("--mcp-config", action="store_true", help="Print stdio MCP configuration for the workspace")
    parser.add_argument("--wheelhouse", type=Path, help="Install hashed dependencies offline from this directory")
    opts = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.platform not in ("darwin", "linux"):
        parser.error("Use CPython 3.12 on macOS or Linux. macOS is the verified reference.")
    if (opts.root is not None) != bool(opts.name) or ((opts.scan or opts.mcp_config) and not opts.root):
        parser.error("Provide ROOT and --name together for project deployment")
    if opts.root is not None:
        root = opts.root.absolute()
        if not root.is_dir():
            parser.error("ROOT must be an existing project folder")
    python = KIT / ".venv/bin/python"
    marker = KIT / ".venv/.librarian-build"
    os.umask(0o077)
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(KIT / ".venv")
    build = manifest_hash()
    moved_or_changed = not marker.is_file() or marker.read_text() != f"{KIT}\n{build}"
    if moved_or_changed:
        options = (["--no-index", "--find-links", str(opts.wheelhouse.absolute())]
                   if opts.wheelhouse else [])
        subprocess.run([python, "-m", "pip", "install", "--require-hashes", *options,
                        "-r", KIT / "requirements.lock"], cwd=KIT, check=True, stdout=sys.stderr if opts.mcp_config else None)
        subprocess.run([python, "-m", "pip", "install", "--no-deps", "--no-build-isolation",
                        "--force-reinstall", KIT], cwd=KIT, check=True, stdout=sys.stderr if opts.mcp_config else None)
        marker.write_text(f"{KIT}\n{build}")
    if opts.tokens:
        subprocess.run([python, "-I", "-c", "from librarian.meter import preload; preload()"], check=True)
    def cli(*args):
        return subprocess.run([python, "-I", "-m", "librarian", *args], check=False,
                              stdout=sys.stderr if opts.mcp_config else None).returncode
    if opts.demo:
        subprocess.run([python, KIT / "scripts/demo.py"], cwd=KIT, check=True, stdout=sys.stderr if opts.mcp_config else None)
    if opts.root:
        exclusion = []
        resolved = root.resolve()
        if KIT != resolved and KIT.is_relative_to(resolved):
            exclusion = ["--exclude-prefix", KIT.relative_to(resolved).as_posix()]
        office = ["--trusted-office"] if opts.trusted_office else []
        if office:
            print("Enable Office parsing only for trusted documents. These workers lack an OS sandbox.", file=sys.stderr)
        if code := cli("init", root, "--name", opts.name, *exclusion, *office):
            if code == 5:
                print("Reuse the original settings or register in a new private LIBRARIAN_HOME.", file=sys.stderr)
            return code
        scan_code = cli("scan", "--workspace", opts.name, "--wait") if opts.scan else 0
        if scan_code not in (0, 7):
            return scan_code
        if opts.mcp_config:
            config = {"command": str(python), "args": ["-I", "-m", "librarian", "serve",
                      "--workspace", opts.name, "--transport", "stdio"]}
            env = {key: os.environ[key] for key in ("LIBRARIAN_HOME", "TIKTOKEN_CACHE_DIR")
                   if key in os.environ}
            if env:
                config["env"] = env
            print(json.dumps({"mcpServers": {"nexus-librarian": config}}, indent=2))
        print(f"Search with {str(KIT / 'librarian.sh')!r} search 'your topic' --workspace {opts.name}", file=sys.stderr)
        return scan_code
    return cli("doctor")


if __name__ == "__main__":
    raise SystemExit(main())
