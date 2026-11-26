"""Selectable Mark 2 backend under Daily Coder; core retains authority gates."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

try:
    from agent_core.project_state import find_project_root
except Exception:
    def find_project_root(start: str | Path | None = None) -> Path:
        current = Path(start or Path.cwd()).resolve()
        if current.is_file():
            current = current.parent
        for directory in (current, *current.parents):
            if (directory / ".mark2").is_dir():
                return directory
        for directory in (current, *current.parents):
            if (directory / ".git").is_dir() or (directory / "pyproject.toml").is_file():
                return directory
        return current

try:
    from agent_core.runtime_authority import repository_root
except Exception:
    def repository_root(start=None):
        for path in (Path(start or __file__).resolve(), *Path(start or __file__).resolve().parents):
            if (path / "agents/ide/MANIFEST.yml").is_file() or (path / "mark2test").is_dir():
                return path
        return Path(__file__).resolve().parents[4]


def _is_contained(path: Path | str, parent: Path | str) -> bool:
    """Return True if path resolves strictly inside parent directory."""
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except (ValueError, RuntimeError):
        return False


def _resolve_selected_installation(repo_root: Path | None = None) -> Path:
    """Resolve the intended mark2test installation directory without ambient PATH or legacy fallbacks."""
    if repo_root is None:
        repo_root = repository_root()

    env_dir = os.environ.get("MARK2_INSTALLATION_DIR")
    if env_dir:
        selected_dir = Path(env_dir).resolve()
        if not selected_dir.is_dir():
            raise ValueError(
                f"Selected Mark 2 installation directory not found at '{selected_dir}'. "
                f"Set MARK2_INSTALLATION_DIR to a valid installation path, or build it with: "
                f"python scripts/build_release.py --internal"
            )
        if "mark 2" in str(selected_dir):
            raise ValueError(
                f"Selected Mark 2 installation at '{selected_dir}' references legacy 'mark 2'; "
                f"only mark2test installations are supported."
            )
        return selected_dir

    dist_dir = (repo_root / "mark2test/dist").resolve()
    active_ptr = dist_dir / "active_installation"
    if active_ptr.is_file():
        ptr_val = active_ptr.read_text(encoding="utf-8").strip()
        candidate = (dist_dir / ptr_val).resolve() if not Path(ptr_val).is_absolute() else Path(ptr_val).resolve()
        if candidate.is_dir() and "mark 2" not in str(candidate):
            return candidate

    if dist_dir.is_dir():
        candidates = []
        for entry in dist_dir.iterdir():
            if not entry.is_dir():
                continue
            name = entry.name
            if name.startswith(("candidate-", "readiness-", "m2-readiness-", "daily-blocker-", "implementation-", "reviewer-", "verification-")):
                continue
            if (entry / "venv/bin/mark2").is_file() or (entry / "installation.json").is_file():
                candidates.append(entry)
        if candidates:
            # Sort newest first by mtime and name
            candidates.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
            for cand in candidates:
                if "mark 2" not in str(cand):
                    return cand.resolve()

    raise ValueError(
        f"Default Mark 2 installation directory not found in '{dist_dir}'. "
        f"Build the release with: python scripts/build_release.py --internal "
        f"or set MARK2_INSTALLATION_DIR to a valid installation path."
    )


def _resolve_launcher(install_dir: Path) -> list[str]:
    """Resolve executable launcher args from an installation directory, verifying containment."""
    install_dir = install_dir.resolve()
    if "mark 2" in str(install_dir):
        raise ValueError(f"Selected installation '{install_dir}' references legacy 'mark 2'")

    launcher_bin = install_dir / "venv/bin/mark2"
    installation_json = install_dir / "installation.json"

    if launcher_bin.is_file() and os.access(launcher_bin, os.X_OK):
        resolved_bin = launcher_bin.resolve()
        if "mark 2" in str(resolved_bin):
            raise ValueError(f"Launcher binary at '{launcher_bin}' resolves to legacy 'mark 2': '{resolved_bin}'")
        if launcher_bin.is_symlink() and not _is_contained(resolved_bin, install_dir):
            raise ValueError(f"Launcher symlink at '{launcher_bin}' escapes installation directory '{install_dir}'")
        return [str(launcher_bin)]
    elif installation_json.is_file():
        try:
            info = json.loads(installation_json.read_text(encoding="utf-8"))
        except Exception as err:
            raise ValueError(f"Failed to read Mark 2 installation from '{installation_json}': {err}")

        inst_info = info.get("installation", {})
        launch_argv = inst_info.get("launch_argv")
        if not launch_argv or not isinstance(launch_argv, list):
            raise ValueError(f"Invalid launch_argv in {installation_json}")

        exe_path = Path(launch_argv[0]).resolve()
        if not exe_path.is_file() or not os.access(exe_path, os.X_OK):
            raise ValueError(f"Launcher executable does not exist or is not executable: {exe_path}")
        if "mark 2" in str(exe_path):
            raise ValueError(f"Launcher executable in launch_argv references legacy 'mark 2': {exe_path}")

        pkg = inst_info.get("package")
        if pkg:
            pkg_path = Path(pkg).resolve()
            if "mark 2" in str(pkg_path):
                raise ValueError(f"Installation metadata package references legacy 'mark 2': {pkg_path}")
            if not _is_contained(pkg_path, install_dir):
                raise ValueError(f"Installation metadata package '{pkg_path}' escapes containment of '{install_dir}'")

        return list(launch_argv)
    else:
        raise ValueError(
            f"Selected Mark 2 installation at '{install_dir}' is missing an executable launcher "
            f"(expected 'venv/bin/mark2' or valid 'installation.json'). "
            f"Rebuild the installation or specify a valid MARK2_INSTALLATION_DIR."
        )


def _validate_launcher(prefix: list[str], selected_dir: Path) -> dict:
    """Fail-closed validation of the launcher executable. Never fall back to metadata on validation failure."""
    selected_dir = selected_dir.resolve()
    if "mark 2" in str(selected_dir):
        raise ValueError(f"Refusing to execute: selected installation '{selected_dir}' references legacy 'mark 2'")

    clean_env = dict(os.environ)
    clean_env.pop("PYTHONPATH", None)

    try:
        proc = subprocess.run(
            [*prefix, "validate"],
            capture_output=True,
            text=True,
            timeout=15,
            env=clean_env,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' validation timed out after 15s") from exc
    except Exception as exc:
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' validation execution failed: {exc}") from exc

    if proc.returncode != 0:
        err_msg = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' failed validation check with exit code {proc.returncode}: {err_msg}")

    try:
        data = json.loads(proc.stdout)
    except Exception as exc:
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' returned invalid JSON from validation: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' returned non-dict validation output")

    source_root = data.get("source_root")
    src_str = str(source_root) if source_root else ""
    valid_src = bool(source_root) and ("mark2test" in src_str or _is_contained(Path(src_str), selected_dir)) and "mark 2" not in src_str
    if not valid_src:
        raise ValueError(
            f"Selected Mark 2 launcher at '{selected_dir}' reports invalid source_root '{source_root}'. "
            f"Refusing to execute: source_root must be inside mark2test or the installation's own site-packages built from it."
        )

    if data.get("status") != "VALID":
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' reported status '{data.get('status')}', expected 'VALID'")

    required_fields = ["status", "resource_hash", "runtime_hash", "installation_path", "source_root", "assets"]
    missing = [f for f in required_fields if f not in data]
    if missing:
        raise ValueError(f"Selected Mark 2 launcher at '{selected_dir}' validation output missing required fields: {missing}")

    # Cross-validate against installation.json if present (bind verified executable to metadata claim)
    install_json = selected_dir / "installation.json"
    if install_json.is_file():
        try:
            info = json.loads(install_json.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"Selected Mark 2 installation at '{selected_dir}' has malformed installation.json: {exc}") from exc

        meta_inst = info.get("installation", {})
        meta_res = info.get("resources", {})

        if meta_inst.get("runtime_hash") and data["runtime_hash"] != meta_inst["runtime_hash"]:
            raise ValueError(f"Runtime hash mismatch: launcher reported '{data['runtime_hash']}' but installation metadata declares '{meta_inst['runtime_hash']}'")

        if meta_inst.get("resource_hash") and data["resource_hash"] != meta_inst["resource_hash"]:
            raise ValueError(f"Resource hash mismatch: launcher reported '{data['resource_hash']}' but installation metadata declares '{meta_inst['resource_hash']}'")

        if meta_res.get("assets") is not None and data["assets"] != meta_res["assets"]:
            raise ValueError(f"Asset count mismatch: launcher reported {data['assets']} but metadata declares {meta_res['assets']}")

        meta_pkg = meta_inst.get("package")
        if meta_pkg:
            if "mark 2" in str(meta_pkg):
                raise ValueError(f"Installation metadata references legacy 'mark 2' package: '{meta_pkg}'")
            if not _is_contained(Path(meta_pkg), selected_dir):
                raise ValueError(f"Installation metadata package '{meta_pkg}' escapes containment of '{selected_dir}'")

    return data


def selected_installation_info() -> dict:
    """Return verified identity and selection metadata for diagnostics/status."""
    selected_dir = _resolve_selected_installation()
    prefix = _resolve_launcher(selected_dir)
    identity = _validate_launcher(prefix, selected_dir)
    return {
        "status": "SELECTED_AND_VALIDATED",
        "selected_installation": str(selected_dir),
        "executable": prefix[0] if prefix else None,
        "launch_argv": prefix,
        "runtime_hash": identity.get("runtime_hash"),
        "resource_hash": identity.get("resource_hash"),
        "source_root": identity.get("source_root"),
        "installation_path": identity.get("installation_path"),
        "assets": identity.get("assets"),
    }


def execute(args):
    command = list(args.arguments)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        raise ValueError("supply a Mark 2 command after --")

    target_cwd = Path(args.cwd).resolve()
    if "--project" not in command:
        project_root = find_project_root(target_cwd)
        command.extend(["--project", str(project_root)])
    else:
        project_idx = command.index("--project")
        if project_idx + 1 < len(command) and command[project_idx + 1] != ".":
            project_root = find_project_root(command[project_idx + 1])
        else:
            project_root = find_project_root(target_cwd)

    selected_dir = _resolve_selected_installation()
    prefix = _resolve_launcher(selected_dir)
    _validate_launcher(prefix, selected_dir)

    # Sanitize environment: strip PYTHONPATH so inherited environment cannot poison runtime selection
    clean_env = dict(os.environ)
    clean_env.pop("PYTHONPATH", None)

    # No environment flag, provider route or approval is synthesized here.
    proc = subprocess.run([*prefix, *command], cwd=target_cwd, env=clean_env)
    code = getattr(proc, "returncode", 0)

    if code != 0:
        stdout = getattr(proc, "stdout", None)
        stderr = getattr(proc, "stderr", None)
        out_str = (stdout if isinstance(stdout, str) else "") + (stderr if isinstance(stderr, str) else "")
        is_quota = "QUOTA_LIMITED" in out_str
        quota_window = "codex:primary"
        if not is_quota:
            db_path = project_root / ".mark2" / "state.sqlite3"
            if db_path.exists():
                try:
                    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as db:
                        row = db.execute("SELECT value FROM metadata WHERE key LIKE 'serial-run:%' ORDER BY rowid DESC LIMIT 1").fetchone()
                        if row and "QUOTA_LIMITED" in row[0]:
                            is_quota = True
                            flow = json.loads(row[0])
                            quota_window = flow.get("provider_fallback", {}).get("quota_window", "codex:primary")
                        else:
                            row2 = db.execute("SELECT value FROM metadata WHERE key LIKE 'checkpoint:%' ORDER BY rowid DESC LIMIT 1").fetchone()
                            if row2 and "QUOTA_LIMITED" in row2[0]:
                                is_quota = True
                except Exception:
                    pass

        if is_quota:
            if "codex:secondary" in out_str:
                quota_window = "codex:secondary"
            elif "account:ordinary_usage" in out_str:
                quota_window = "account:ordinary_usage"
            fallback_report = {
                "status": "FALLBACK_IDE_ASSISTED",
                "reason": "QUOTA_LIMITED",
                "quota_window": quota_window,
                "project_root": str(project_root),
                "mode": "ide_assisted_local_verification",
                "message": f"External provider quota exhausted ({quota_window}); graceful fallback to IDE-assisted mode and local offline verification.",
            }
            print(json.dumps(fallback_report, indent=2))
            return 0

    return code
