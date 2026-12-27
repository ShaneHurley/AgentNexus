"""Live paired evaluation harness for Daily Coder.

Compares three arms from identical starting commits in fresh git worktrees:
1. direct_cli: direct subscription CLI (codex exec or agy -p) or configured command
2. daily_coder_no_context_lookup: Daily Coder with researcher context.find/context.open disabled
3. daily_coder_patch12: Daily Coder with Patches 1-2 enabled

Reuses daily_coder.benchmark reporting conventions while keeping live/paired
measurements separate from the synthetic mock-only route benchmark.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import sqlite3
import statistics
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import InvocationResult, TokenUsage, ToolCall
from .orchestrator import Orchestrator
from .providers.base import Provider
from .providers.command import CommandProvider
from .providers.mock import MockProvider
from .state_store import StateStore
from .util import canonical_json, load_json, sha256_text

ARM_DIRECT_CLI = "direct_cli"
ARM_DC_NO_CONTEXT = "daily_coder_no_context_lookup"
ARM_DC_PATCH12 = "daily_coder_patch12"
ALL_ARMS = (ARM_DIRECT_CLI, ARM_DC_NO_CONTEXT, ARM_DC_PATCH12)

HOST_MODELS: dict[str, tuple[str, ...]] = {
    "codex": ("gpt-6.2-sol", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna"),
    "agy": (
        "gemini-4-hydrogen-medium",
        "gemini-4-hydrogen-low",
        "gemini-4-hydrogen-high",
        "gemini-3.8-flash",
        "gemini-3.8-pro",
        "pro",
        "flash",
    ),
}
DEFAULT_HOST_MODEL: dict[str, str] = {
    "codex": "gpt-6.2-sol",
    "agy": "gemini-4-hydrogen-medium",
}
DEFAULT_HOST_LAUNCH_TOKENS: dict[str, int] = {
    "codex": 26500,
    "agy": 26500,
}

_HOST_STRIPPED_ENV: dict[str, tuple[str, ...]] = {
    "agy": (
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_CLOUD_PROJECT",
    ),
    "codex": (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "OPENAI_BASE_URL",
    ),
}


def default_calibration_path(dc_root: str | Path) -> Path:
    return Path(dc_root).resolve() / ".daily-coder" / "calibration.json"


def _parse_model_catalog_output(host: str, stdout: str) -> tuple[str, ...]:
    text = (stdout or "").strip()
    if not text:
        return ()
    try:
        obj = json.loads(text)
        items = obj.get("models") if isinstance(obj, dict) else obj
        if isinstance(items, list):
            found = []
            for item in items:
                if isinstance(item, str) and item.strip():
                    found.append(item.strip())
                elif isinstance(item, dict):
                    slug = item.get("slug") or item.get("id") or item.get("model")
                    if isinstance(slug, str) and slug.strip():
                        found.append(slug.strip())
            return tuple(dict.fromkeys(found))
        return ()
    except ValueError:
        pass
    found = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.lower().startswith(("id\t", "model\t", "slug\t", "---")):
            continue
        tok = line.split("\t")[0].split()[0].strip()
        if tok:
            found.append(tok)
    return tuple(dict.fromkeys(found))


def discover_host_models(host: str, *, timeout: int = 15) -> tuple[tuple[str, ...], bool]:
    """Query live host model catalog (`agy models` / `codex debug models`), falling back to HOST_MODELS on failure."""
    if host not in HOST_MODELS:
        raise ValueError(f"unsupported host: {host}")
    binary = _find_host_executable(host)
    if not binary:
        print(f"Warning: {host} binary not found; falling back to built-in HOST_MODELS list.", flush=True)
        return HOST_MODELS[host], True
    cmd = [binary, "models"] if host == "agy" else [binary, "debug", "models"]
    try:
        cp = subprocess.run(
            cmd,
            env=_sanitized_host_env(host),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if cp.returncode == 0:
            parsed = _parse_model_catalog_output(host, cp.stdout)
            if parsed:
                return parsed, False
        reason = cp.stderr.strip()[:200] or f"exit {cp.returncode}"
    except Exception as exc:
        reason = str(exc)
    print(
        f"Warning: live model catalog command ({' '.join(cmd)}) failed ({reason}); "
        f"falling back to built-in HOST_MODELS list.",
        flush=True,
    )
    return HOST_MODELS[host], True


def validate_host_model(host: str, model: str) -> None:
    if host not in HOST_MODELS:
        raise ValueError(f"unsupported host: {host}")
    allowed, used_fallback = discover_host_models(host)
    if model not in allowed:
        source = "fallback HOST_MODELS" if used_fallback else f"live {host} catalog"
        raise ValueError(f"model {model!r} is not in {source} model list: {', '.join(allowed)}")


def _sanitized_host_env(host: str) -> dict[str, str]:
    env = dict(os.environ)
    for key in _HOST_STRIPPED_ENV.get(host, ()):
        env.pop(key, None)
    return env


def _build_host_command(
    host: str,
    binary: str,
    model: str,
    effort: str,
    worktree: Path,
    *,
    prompt: str,
    role_mode: bool = False,
) -> list[str]:
    if host == "codex":
        sandbox = "read-only" if role_mode else "workspace-write"
        return [
            binary,
            "exec",
            "--json",
            "-m",
            model,
            "-c",
            'forced_login_method="chatgpt"',
            "-c",
            f'model_reasoning_effort="{effort}"',
            "-s",
            sandbox,
            "-C",
            str(worktree),
            "-",
        ]
    if host == "agy":
        cmd = [
            binary,
            "--settings",
            '{"useG1Credits":false}',
            "-p",
            prompt,
            "--model",
            model,
            "--output-format",
            "json",
        ]
        if role_mode:
            cmd.extend(["--mode", "plan", "--sandbox"])
        else:
            cmd.append("--sandbox")
        return cmd
    raise ValueError(f"unsupported host: {host}")


@dataclass(frozen=True)
class EvalTask:
    task_id: str
    task_dir: Path
    repo: Path
    starting_commit: str
    request: str
    acceptance_criteria: Any
    verifier_command: list[str]
    visible_test_command: list[str] | None
    held_out_paths: tuple[str, ...]
    task_sha256: str
    verifier_sha256: str


def _parse_command(cmd: str | list[str] | None) -> list[str] | None:
    if cmd is None:
        return None
    if isinstance(cmd, list):
        if not cmd or not all(isinstance(x, str) and x for x in cmd):
            raise ValueError(f"invalid command list: {cmd!r}")
        return list(cmd)
    if isinstance(cmd, str) and cmd.strip():
        return shlex.split(cmd)
    raise ValueError(f"invalid command: {cmd!r}")


def _sha256_tree(directory: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(directory.rglob("*")):
        if p.is_file():
            rel = p.relative_to(directory).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(b"\0")
            h.update(p.read_bytes())
            h.update(b"\0")
    return h.hexdigest()


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def load_and_freeze_task(
    task_dir: str | Path,
    *,
    repo_override: str | Path | None = None,
    freeze_dir: Path | None = None,
) -> EvalTask:
    """Load a task directory, verify held-out isolation, and freeze hashes."""
    tdir = Path(task_dir).resolve()
    manifest_path = tdir / "task.json"
    if not manifest_path.is_file():
        raise ValueError(f"task.json not found in {tdir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    task_id = str(manifest.get("id") or tdir.name)
    repo_raw = repo_override or manifest.get("repo")
    if not repo_raw:
        raise ValueError(f"task {task_id}: repo path must be provided via --repo or task.json")
    repo = Path(repo_raw).resolve()
    if not repo.is_dir():
        raise ValueError(f"task {task_id}: repo directory does not exist: {repo}")
    if _is_relative_to(tdir, repo):
        raise ValueError(f"task {task_id}: held-out task directory {tdir} must be stored outside repository {repo}")

    starting_commit = str(manifest.get("starting_commit") or "").strip()
    if not starting_commit:
        raise ValueError(f"task {task_id}: starting_commit is required")

    if "request_file" in manifest:
        req_path = (tdir / manifest["request_file"]).resolve()
        if not _is_relative_to(req_path, tdir) or not req_path.is_file():
            raise ValueError(f"task {task_id}: invalid request_file {manifest['request_file']}")
        request_bytes = req_path.read_bytes()
        request_text = request_bytes.decode("utf-8")
    elif isinstance(manifest.get("request"), str):
        request_text = manifest["request"]
        request_bytes = request_text.encode("utf-8")
    else:
        raise ValueError(f"task {task_id}: request or request_file is required")

    if manifest.get("request_sha256"):
        actual_req_sha = hashlib.sha256(request_bytes).hexdigest()
        if actual_req_sha != manifest["request_sha256"]:
            raise ValueError(f"task {task_id}: request_sha256 mismatch")

    if "acceptance_criteria_file" in manifest:
        ac_path = (tdir / manifest["acceptance_criteria_file"]).resolve()
        if not _is_relative_to(ac_path, tdir) or not ac_path.is_file():
            raise ValueError(f"task {task_id}: invalid acceptance_criteria_file")
        ac_text = ac_path.read_text(encoding="utf-8")
        try:
            acceptance_criteria = json.loads(ac_text)
        except ValueError:
            acceptance_criteria = ac_text
    elif "acceptance_criteria" in manifest:
        acceptance_criteria = manifest["acceptance_criteria"]
    else:
        raise ValueError(f"task {task_id}: acceptance_criteria or acceptance_criteria_file is required")

    verifier_cmd = _parse_command(manifest.get("verifier_command"))
    if not verifier_cmd:
        raise ValueError(f"task {task_id}: verifier_command is required")
    visible_cmd = _parse_command(manifest.get("visible_test_command"))
    held_out_paths = tuple(str(x) for x in (manifest.get("held_out_paths") or ()))

    task_sha256 = _sha256_tree(tdir)
    verifier_sha256 = sha256_text(canonical_json(verifier_cmd))
    if manifest.get("verifier_sha256") and verifier_sha256 != manifest["verifier_sha256"]:
        script_matched = False
        for tok in verifier_cmd:
            cand = (tdir / tok).resolve()
            if _is_relative_to(cand, tdir) and cand.is_file():
                if hashlib.sha256(cand.read_bytes()).hexdigest() == manifest["verifier_sha256"]:
                    script_matched = True
                    verifier_sha256 = manifest["verifier_sha256"]
                    break
        if not script_matched:
            raise ValueError(f"task {task_id}: verifier_sha256 mismatch")

    if freeze_dir is not None:
        freeze_dir.mkdir(parents=True, exist_ok=True)
        frozen_path = freeze_dir / f"{task_id}.frozen.json"
        if frozen_path.exists():
            os.chmod(frozen_path, 0o600)
        frozen_payload = {
            "task_id": task_id,
            "task_dir": str(tdir),
            "repo": str(repo),
            "starting_commit": starting_commit,
            "request_sha256": hashlib.sha256(request_bytes).hexdigest(),
            "verifier_command": verifier_cmd,
            "verifier_sha256": verifier_sha256,
            "task_sha256": task_sha256,
            "frozen_at": time.time(),
        }
        frozen_path.write_text(json.dumps(frozen_payload, indent=2) + "\n", encoding="utf-8")
        os.chmod(frozen_path, 0o400)

    return EvalTask(
        task_id=task_id,
        task_dir=tdir,
        repo=repo,
        starting_commit=starting_commit,
        request=request_text,
        acceptance_criteria=acceptance_criteria,
        verifier_command=verifier_cmd,
        visible_test_command=visible_cmd,
        held_out_paths=held_out_paths,
        task_sha256=task_sha256,
        verifier_sha256=verifier_sha256,
    )


def _run_command_in_worktree(
    cmd: list[str],
    worktree: Path,
    *,
    task_dir: Path | None = None,
    timeout: int = 600,
) -> dict[str, Any]:
    resolved_cmd = []
    for i, tok in enumerate(cmd):
        if i > 0 and task_dir is not None:
            cand = task_dir / tok
            if cand.exists():
                resolved_cmd.append(str(cand.resolve()))
                continue
        resolved_cmd.append(tok)
    env = dict(os.environ)
    if task_dir is not None:
        env["EVAL_TASK_DIR"] = str(task_dir)
    env["EVAL_WORKTREE"] = str(worktree)
    t0 = time.perf_counter()
    try:
        cp = subprocess.run(
            resolved_cmd,
            cwd=str(worktree),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "passed": cp.returncode == 0,
            "returncode": cp.returncode,
            "duration_s": round(time.perf_counter() - t0, 4),
            "stdout_tail": (cp.stdout or "")[-2000:],
            "stderr_tail": (cp.stderr or "")[-2000:],
            "error": None,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "passed": False,
            "returncode": None,
            "duration_s": round(time.perf_counter() - t0, 4),
            "stdout_tail": (exc.stdout or "")[-2000:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": "",
            "error": f"timeout after {timeout}s",
        }
    except OSError as exc:
        return {
            "passed": False,
            "returncode": None,
            "duration_s": round(time.perf_counter() - t0, 4),
            "stdout_tail": "",
            "stderr_tail": "",
            "error": str(exc),
        }


def _create_worktree(repo: Path, starting_commit: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cp = subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "--detach", str(dest), starting_commit],
        capture_output=True,
        text=True,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"git worktree add failed for {starting_commit}: {cp.stderr.strip()}")


def _remove_worktree(repo: Path, dest: Path) -> None:
    if dest.exists():
        subprocess.run(
            ["git", "-C", str(repo), "worktree", "remove", "--force", str(dest)],
            capture_output=True,
            text=True,
        )
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
    subprocess.run(["git", "-C", str(repo), "worktree", "prune"], capture_output=True, text=True)


def _measure_diff_size(worktree: Path, starting_commit: str) -> dict[str, Any]:
    untracked = subprocess.run(
        ["git", "-C", str(worktree), "ls-files", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
    )
    untracked_files = [line for line in untracked.stdout.splitlines() if line.strip()]
    if untracked_files:
        subprocess.run(["git", "-C", str(worktree), "add", "-N", "--", *untracked_files], capture_output=True, text=True)
    numstat = subprocess.run(
        ["git", "-C", str(worktree), "diff", "--numstat", starting_commit],
        capture_output=True,
        text=True,
    )
    raw_diff = subprocess.run(
        ["git", "-C", str(worktree), "diff", starting_commit],
        capture_output=True,
        text=True,
    )
    files_changed = 0
    lines_added = 0
    lines_deleted = 0
    for line in numstat.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            files_changed += 1
            if parts[0].isdigit():
                lines_added += int(parts[0])
            if parts[1].isdigit():
                lines_deleted += int(parts[1])
    return {
        "files_changed": files_changed,
        "lines_added": lines_added,
        "lines_deleted": lines_deleted,
        "total_changed_lines": lines_added + lines_deleted,
        "diff_bytes": len(raw_diff.stdout.encode("utf-8")),
    }


def _read_quota(quota_command: list[str] | None, *, label: str) -> dict[str, Any] | None:
    if not quota_command:
        return None
    try:
        cp = subprocess.run(quota_command, capture_output=True, text=True, timeout=30)
        if cp.returncode != 0:
            return {"status": "error", "label": label, "returncode": cp.returncode, "stderr": cp.stderr[-500:]}
        try:
            data = json.loads(cp.stdout)
            return {"status": "ok", "label": label, "observed_at": time.time(), "data": data}
        except ValueError:
            return {"status": "raw", "label": label, "observed_at": time.time(), "raw": cp.stdout[-1000:]}
    except Exception as exc:
        return {"status": "error", "label": label, "error": str(exc)}


def _find_host_executable(host: str) -> str | None:
    binary_name = {"codex": "codex", "agy": "agy"}[host]
    found = shutil.which(binary_name)
    if found:
        return found
    candidates = [Path.home() / ".local/bin" / binary_name]
    if host == "codex":
        for app in ("ChatGPT", "Codex"):
            candidates.append(
                Path("/Applications") / f"{app}.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
            )
    return next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)


def _parse_codex_jsonl(stdout: str) -> dict[str, Any]:
    """Extract usage and model info from `codex exec --json` JSONL events."""
    usage: dict[str, Any] = {}
    observed_model: str | None = None
    last_text: str | None = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            if ev.get("model"):
                observed_model = str(ev["model"])
            if isinstance(ev.get("usage"), dict):
                usage = ev["usage"]
            msg = ev.get("msg") if isinstance(ev.get("msg"), dict) else {}
            if isinstance(msg.get("usage"), dict):
                usage = msg["usage"]
            if ev.get("type") == "item.completed" and isinstance(ev.get("item"), dict):
                if ev["item"].get("text"):
                    last_text = str(ev["item"]["text"])
            elif ev.get("text"):
                last_text = str(ev["text"])
    in_tok = usage.get("input_tokens")
    out_tok = usage.get("output_tokens")
    cached_tok = usage.get("cached_input_tokens", usage.get("cached_tokens"))
    reason_tok = usage.get("reasoning_output_tokens", usage.get("reasoning_tokens"))
    tot_tok = usage.get("total_tokens")
    if tot_tok is None and isinstance(in_tok, int) and isinstance(out_tok, int):
        tot_tok = in_tok + out_tok
    return {
        "input_tokens": in_tok if isinstance(in_tok, int) else None,
        "output_tokens": out_tok if isinstance(out_tok, int) else None,
        "total_tokens": tot_tok if isinstance(tot_tok, int) else None,
        "cached_tokens": cached_tok if isinstance(cached_tok, int) else None,
        "reasoning_tokens": reason_tok if isinstance(reason_tok, int) else None,
        "cost_usd": None,
        "evidence_status": "reported" if isinstance(in_tok, int) and isinstance(out_tok, int) else "unknown",
        "observed_model": observed_model,
        "output_text": last_text,
    }


def _parse_agy_json(stdout: str) -> dict[str, Any]:
    """Extract usage and model info from `agy -p --output-format json`."""
    try:
        obj = json.loads(stdout)
    except ValueError:
        return {
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "cached_tokens": None,
            "reasoning_tokens": None,
            "cost_usd": None,
            "evidence_status": "unknown",
            "observed_model": None,
            "output_text": stdout[-2000:],
        }
    usage = obj.get("usage") if isinstance(obj, dict) and isinstance(obj.get("usage"), dict) else {}
    in_tok = usage.get("input_tokens")
    out_tok = usage.get("output_tokens")
    cached_tok = usage.get("cache_read_tokens", usage.get("cached_tokens", usage.get("cached_input_tokens")))
    reason_tok = usage.get("thinking_tokens", usage.get("reasoning_tokens"))
    output_text = None
    if isinstance(obj, dict):
        for field in ("response", "result", "text"):
            if isinstance(obj.get(field), str) and obj[field]:
                output_text = obj[field]
                break
    tot_tok = usage.get("total_tokens")
    if tot_tok is None and isinstance(in_tok, int) and isinstance(out_tok, int):
        tot_tok = in_tok + out_tok
    return {
        "input_tokens": in_tok if isinstance(in_tok, int) else None,
        "output_tokens": out_tok if isinstance(out_tok, int) else None,
        "total_tokens": tot_tok if isinstance(tot_tok, int) else None,
        "cached_tokens": cached_tok if isinstance(cached_tok, int) else None,
        "reasoning_tokens": reason_tok if isinstance(reason_tok, int) else None,
        "cost_usd": None,
        "evidence_status": "reported" if isinstance(in_tok, int) and isinstance(out_tok, int) else "unknown",
        "observed_model": obj.get("model") if isinstance(obj, dict) else None,
        "output_text": output_text,
    }


class HostCLIRoleProvider(Provider):
    """Subscription CLI adapter for Daily Coder roles (codex exec or agy -p without API keys)."""

    def __init__(
        self,
        host: str,
        model: str,
        effort: str = "medium",
        timeout: int = 600,
        *,
        worktree: str | Path | None = None,
    ):
        if host not in {"codex", "agy"}:
            raise ValueError(f"unsupported host: {host}")
        self.host = host
        self.name = f"{host}_cli"
        self.billing_kind = "subscription"
        self.model = model
        self.effort = effort
        self.timeout = timeout
        self.worktree = Path(worktree).resolve() if worktree else Path.cwd().resolve()
        self.subscription_models = (model,)
        self.response_formats: dict[str, str] = {}
        self.binary = _find_host_executable(host)
        if not self.binary:
            raise RuntimeError(f"host CLI executable for {host} not found")

    def invoke(self, request):
        prompt_payload = {
            "role": request.role,
            "prompt": request.prompt,
            "input_packet": request.input_packet,
            "tools": list(request.tools),
            "tool_results": list(request.tool_results),
            "turn": request.turn,
            "output_schema": request.output_schema,
            "instructions": (
                "Respond with a single valid JSON object matching output_schema, or "
                '{"tool_calls": [{"name": "...", "arguments": {...}, "call_id": "..."}]} '
                "to invoke Daily Coder tools."
            ),
        }
        brief = json.dumps(prompt_payload, ensure_ascii=False)
        cmd = _build_host_command(
            self.host,
            self.binary,
            self.model,
            self.effort,
            self.worktree,
            prompt=brief,
            role_mode=True,
        )
        env = _sanitized_host_env(self.host)
        if self.host == "codex":
            cp = subprocess.run(
                cmd,
                input=brief,
                cwd=str(self.worktree),
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            if cp.returncode != 0:
                raise RuntimeError(f"codex exec failed: {cp.stderr[-1500:]}")
            parsed = _parse_codex_jsonl(cp.stdout)
        else:
            cp = subprocess.run(
                cmd,
                cwd=str(self.worktree),
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            if cp.returncode != 0:
                raise RuntimeError(f"agy -p failed: {cp.stderr[-1500:]}")
            parsed = _parse_agy_json(cp.stdout)

        raw_text = (parsed.get("output_text") or "").strip()
        obj: dict[str, Any] = {}
        if not raw_text:
            fmt_status = "empty"
        else:
            try:
                decoded = json.loads(raw_text)
                if isinstance(decoded, dict):
                    obj = decoded
                    fmt_status = "valid_json"
                else:
                    obj = {"raw_output": raw_text}
                    fmt_status = "unparseable"
            except ValueError:
                obj = {"raw_output": raw_text}
                fmt_status = "unparseable"
        self.response_formats[request.idempotency_key] = fmt_status

        calls = [
            ToolCall(name=c["name"], arguments=c.get("arguments") or {}, call_id=c.get("call_id", ""))
            for c in (obj.get("tool_calls") or [])
        ]
        usage = TokenUsage(
            input_tokens=parsed["input_tokens"],
            output_tokens=parsed["output_tokens"],
            total_tokens=parsed["total_tokens"],
            cached_tokens=parsed["cached_tokens"],
            reasoning_tokens=parsed["reasoning_tokens"],
            cost_usd=parsed["cost_usd"],
            evidence_status=parsed["evidence_status"],
        )
        return InvocationResult(
            output=obj.get("output", obj) if not calls else None,
            tool_calls=calls,
            input_tokens=parsed["input_tokens"],
            output_tokens=parsed["output_tokens"],
            usage=usage,
            model=parsed["observed_model"] or self.model,
        )


def _format_direct_prompt(task: EvalTask) -> str:
    ac = task.acceptance_criteria
    ac_text = json.dumps(ac, indent=2) if not isinstance(ac, str) else ac
    return (
        f"Task ID: {task.task_id}\n\n"
        f"Request:\n{task.request.strip()}\n\n"
        f"Acceptance Criteria:\n{ac_text.strip()}\n\n"
        "Implement the fix directly in this repository worktree and run relevant visible tests."
    )


def _run_direct_cli_arm(
    task: EvalTask,
    worktree: Path,
    *,
    host: str,
    model: str,
    effort: str,
    provider_name: str,
    direct_cli_command: str | None = None,
    timeout: int = 900,
) -> dict[str, Any]:
    prompt = _format_direct_prompt(task)
    if direct_cli_command:
        cmd = _parse_command(direct_cli_command)
        assert cmd is not None
        payload = {
            "task_id": task.task_id,
            "worktree": str(worktree),
            "starting_commit": task.starting_commit,
            "model": model,
            "effort": effort,
            "prompt": prompt,
        }
        cp = subprocess.run(cmd, input=json.dumps(payload), cwd=str(worktree), capture_output=True, text=True, timeout=timeout)
        if cp.returncode != 0:
            return {
                "status": "FAILED",
                "provider": "direct_cli_command",
                "error": cp.stderr[-1500:] or f"exit {cp.returncode}",
                "usage": _empty_usage(),
                "roles": [],
                "retries": 0,
                "repairs": 0,
                "unparseable_responses": 0,
            }
        obj = json.loads(cp.stdout) if cp.stdout.strip() else {}
        u = obj.get("usage") if isinstance(obj.get("usage"), dict) else obj
        in_tok = u.get("input_tokens") if isinstance(u.get("input_tokens"), int) else None
        out_tok = u.get("output_tokens") if isinstance(u.get("output_tokens"), int) else None
        cached_tok = u.get("cached_tokens") if isinstance(u.get("cached_tokens"), int) else None
        reason_tok = u.get("reasoning_tokens") if isinstance(u.get("reasoning_tokens"), int) else None
        tot_tok = u.get("total_tokens") if isinstance(u.get("total_tokens"), int) else (
            in_tok + out_tok if in_tok is not None and out_tok is not None else None
        )
        ev = u.get("evidence_status") or ("reported" if in_tok is not None and out_tok is not None else "unknown")
        usage = {
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "cached_tokens": cached_tok,
            "reasoning_tokens": reason_tok,
            "cost_usd": u.get("cost_usd"),
            "evidence_status": ev,
        }
        return {
            "status": obj.get("status", "COMPLETE"),
            "provider": obj.get("provider", "direct_cli_command"),
            "error": None,
            "usage": usage,
            "roles": [{"role": "direct_cli", "phase": "DIRECT", "model": obj.get("model", model), "response_format_status": "valid_json", **usage}],
            "retries": 0,
            "repairs": 0,
            "unparseable_responses": 0,
        }

    if provider_name == "mock":
        usage = {
            "input_tokens": 120,
            "output_tokens": 40,
            "total_tokens": 160,
            "cached_tokens": None,
            "reasoning_tokens": None,
            "cost_usd": 0.0,
            "evidence_status": "reported",
        }
        return {
            "status": "SIMULATED",
            "provider": "mock",
            "error": None,
            "usage": usage,
            "roles": [{"role": "direct_cli", "phase": "DIRECT", "model": model, "response_format_status": "valid_json", **usage}],
            "retries": 0,
            "repairs": 0,
            "unparseable_responses": 0,
        }

    binary = _find_host_executable(host)
    if not binary:
        return {
            "status": "FAILED",
            "provider": f"{host}_cli",
            "error": f"{host} CLI executable not found",
            "usage": _empty_usage(),
            "roles": [],
            "retries": 0,
            "repairs": 0,
            "unparseable_responses": 0,
        }
    cmd = _build_host_command(host, binary, model, effort, worktree, prompt=prompt, role_mode=False)
    env = _sanitized_host_env(host)
    if host == "codex":
        cp = subprocess.run(cmd, input=prompt, cwd=str(worktree), env=env, capture_output=True, text=True, timeout=timeout)
        parsed = _parse_codex_jsonl(cp.stdout)
        prov_label = "codex_exec"
    else:
        cp = subprocess.run(cmd, cwd=str(worktree), env=env, capture_output=True, text=True, timeout=timeout)
        parsed = _parse_agy_json(cp.stdout)
        prov_label = "agy_cli"

    usage = {
        "input_tokens": parsed["input_tokens"],
        "output_tokens": parsed["output_tokens"],
        "total_tokens": parsed["total_tokens"],
        "cached_tokens": parsed["cached_tokens"],
        "reasoning_tokens": parsed["reasoning_tokens"],
        "cost_usd": parsed["cost_usd"],
        "evidence_status": parsed["evidence_status"],
    }
    return {
        "status": "COMPLETE" if cp.returncode == 0 else "FAILED",
        "provider": prov_label,
        "error": None if cp.returncode == 0 else (cp.stderr[-1500:] or f"exit {cp.returncode}"),
        "usage": usage,
        "roles": [{"role": "direct_cli", "phase": "DIRECT", "model": parsed["observed_model"] or model, "response_format_status": "text", **usage}],
        "retries": 0,
        "repairs": 0,
        "unparseable_responses": 0,
    }


def _empty_usage() -> dict[str, Any]:
    return {
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "cached_tokens": None,
        "reasoning_tokens": None,
        "cost_usd": None,
        "evidence_status": "unknown",
    }


def _collect_daily_coder_usage(
    orchestrator: Orchestrator,
    store: StateStore,
    run_id: str,
    *,
    provider: Provider | None = None,
) -> dict[str, Any]:
    invocations = store.invocations(run_id, 100000)
    with sqlite3.connect(store.path) as conn:
        rows = conn.execute(
            "SELECT path FROM artifacts WHERE run_id=? AND kind='provider_usage' ORDER BY rowid",
            (run_id,),
        ).fetchall()
    usage_by_idem: dict[str, dict[str, Any]] = {}
    for (path_str,) in rows:
        p = Path(path_str)
        if p.is_file():
            env = json.loads(p.read_text(encoding="utf-8"))
            payload = env.get("payload") if isinstance(env, dict) else None
            if isinstance(payload, dict) and payload.get("idempotency_key"):
                usage_by_idem[str(payload["idempotency_key"])] = payload

    response_formats = getattr(provider, "response_formats", {}) if provider is not None else {}
    roles: list[dict[str, Any]] = []
    retries = 0
    unparseable_responses = 0
    for inv in invocations:
        idem = str(inv.get("idem_key") or "")
        is_retry = ":retry" in idem
        if is_retry:
            retries += 1
        ev = usage_by_idem.get(idem, {})
        in_tok = ev.get("input_tokens") if "input_tokens" in ev else inv.get("input_tokens")
        out_tok = ev.get("output_tokens") if "output_tokens" in ev else inv.get("output_tokens")
        if in_tok is not None and not isinstance(in_tok, int):
            in_tok = None
        if out_tok is not None and not isinstance(out_tok, int):
            out_tok = None
        cached_tok = ev.get("cached_tokens") if isinstance(ev.get("cached_tokens"), int) else None
        reason_tok = ev.get("reasoning_tokens") if isinstance(ev.get("reasoning_tokens"), int) else None
        cost_usd = ev.get("cost_usd")
        tot_tok = in_tok + out_tok if (in_tok is not None and out_tok is not None) else None
        ev_status = ev.get("evidence_status") or ("reported" if tot_tok is not None else "unknown")
        fmt_status = response_formats.get(idem, "valid_json" if inv.get("status") == "ok" else "unknown")
        if fmt_status in {"unparseable", "empty"}:
            unparseable_responses += 1
        roles.append(
            {
                "role": inv.get("role"),
                "phase": inv.get("phase"),
                "idem_key": idem,
                "is_retry": is_retry,
                "status": inv.get("status"),
                "model": ev.get("model") or inv.get("model"),
                "response_format_status": fmt_status,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "total_tokens": tot_tok,
                "cached_tokens": cached_tok,
                "reasoning_tokens": reason_tok,
                "cost_usd": cost_usd,
                "evidence_status": ev_status,
            }
        )

    def _sum_strict(field: str) -> int | float | None:
        if not roles:
            return None
        vals = [r[field] for r in roles]
        if any(v is None for v in vals):
            return None
        return sum(vals)

    statuses = [r["evidence_status"] for r in roles]
    if not roles or all(s == "unknown" for s in statuses):
        agg_status = "unknown"
    elif any(s == "unknown" or r["total_tokens"] is None for s, r in zip(statuses, roles)):
        agg_status = "partial"
    else:
        agg_status = "reported"

    return {
        "usage": {
            "input_tokens": _sum_strict("input_tokens"),
            "output_tokens": _sum_strict("output_tokens"),
            "total_tokens": _sum_strict("total_tokens"),
            "cached_tokens": _sum_strict("cached_tokens"),
            "reasoning_tokens": _sum_strict("reasoning_tokens"),
            "cost_usd": _sum_strict("cost_usd"),
            "evidence_status": agg_status,
        },
        "roles": roles,
        "retries": retries,
        "unparseable_responses": unparseable_responses,
    }


def _build_dc_provider(
    provider_name: str,
    *,
    host: str,
    model: str,
    effort: str,
    worktree: Path,
    provider_command: str | None = None,
) -> tuple[Provider, str]:
    if provider_name == "mock":
        prov = MockProvider()
        prov.subscription_models = (model,)
        return prov, "mock"
    if provider_name == "command":
        if not provider_command:
            raise ValueError("--provider-command is required when --provider=command")
        prov = CommandProvider(provider_command)
        prov.subscription_models = (model,)
        return prov, "command"
    if provider_name == "host":
        prov = HostCLIRoleProvider(host=host, model=model, effort=effort, worktree=worktree)
        return prov, prov.name
    raise ValueError(f"unsupported live_benchmark provider: {provider_name}")


def _run_daily_coder_arm(
    dc_root: Path,
    task: EvalTask,
    worktree: Path,
    *,
    arm: str,
    provider: Provider,
    provider_label: str,
    live: bool,
    model: str,
    state_path: Path,
) -> dict[str, Any]:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    store = StateStore(state_path)
    disabled = {"researcher": ["context.find", "context.open"]} if arm == ARM_DC_NO_CONTEXT else None
    orchestrator = Orchestrator(
        dc_root,
        store,
        provider,
        live=live,
        disabled_tools=disabled,
        model_override=model,
    )
    run_id = orchestrator.create(task.request, worktree, held_out_paths=task.held_out_paths)
    error_msg = None
    try:
        result = orchestrator.run(run_id)
        if result.get("status") == "WAITING_HUMAN" and result.get("plan_hash"):
            store.decide_approval(
                run_id,
                "plan",
                result["plan_hash"],
                "approved",
                "eval-harness",
                "pre-authorized paired evaluation in isolated worktree",
            )
            result = orchestrator.run(run_id)
    except Exception as exc:
        error_msg = str(exc)
        result = store.get(run_id)
    usage_info = _collect_daily_coder_usage(orchestrator, store, run_id, provider=provider)
    packet_metrics = orchestrator.artifacts.load(run_id, "packet_metrics") if arm == ARM_DC_PATCH12 else None
    return {
        "run_id": run_id,
        "status": result.get("status"),
        "provider": provider_label,
        "error": error_msg,
        "usage": usage_info["usage"],
        "roles": usage_info["roles"],
        "retries": usage_info["retries"],
        "repairs": result.get("repair_cycles", 0),
        "unparseable_responses": usage_info["unparseable_responses"],
        "packet_metrics": packet_metrics,
    }


def calibrate_host(
    host: str,
    model: str | None = None,
    *,
    effort: str = "medium",
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Make one minimal role call for the host and record fixed token cost per CLI launch."""
    from .models import Invocation

    resolved_model = model or DEFAULT_HOST_MODEL[host]
    validate_host_model(host, resolved_model)
    with tempfile.TemporaryDirectory(prefix=f"dc-cal-{host}-") as tmp:
        prov = HostCLIRoleProvider(host=host, model=resolved_model, effort=effort, worktree=Path(tmp))
        res = prov.invoke(
            Invocation(
                run_id="calibrate",
                role="researcher",
                prompt='Respond with {"ok": true}.',
                input_packet={"ping": "ok"},
                model_tier="mid",
                max_output_tokens=64,
                idempotency_key=f"cal-{host}",
                output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
            )
        )
    u = res.usage
    total = u.total_tokens if (u and isinstance(u.total_tokens, int)) else (
        (res.input_tokens + res.output_tokens)
        if isinstance(res.input_tokens, int) and isinstance(res.output_tokens, int)
        else None
    )
    entry = {
        "host": host,
        "model": res.model or resolved_model,
        "effort": effort,
        "fixed_cost_tokens": total,
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "cached_tokens": u.cached_tokens if u else None,
        "response_format_status": prov.response_formats.get(f"cal-{host}", "unknown"),
        "calibrated_at": time.time(),
    }
    data: dict[str, Any] = {}
    if output_path is not None:
        p = Path(output_path)
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                data = {}
        data[host] = entry
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    else:
        data[host] = entry
    return data


def estimate_live_run(
    dc_root: str | Path,
    task_dirs: list[str | Path],
    *,
    repo: str | Path | None = None,
    host: str = "codex",
    model: str | None = None,
    fixed_cost_tokens: int | None = None,
    calibration_file: str | Path | None = None,
) -> dict[str, Any]:
    """Run a mock dry run to count Daily Coder calls and estimate live token range."""
    dc_root = Path(dc_root).resolve()
    resolved_model = model or DEFAULT_HOST_MODEL[host]
    calibrated = False
    if fixed_cost_tokens is None:
        cal_path = Path(calibration_file) if calibration_file is not None else default_calibration_path(dc_root)
        if cal_path.is_file():
            cal_data = json.loads(cal_path.read_text(encoding="utf-8"))
            host_cal = cal_data.get(host) if isinstance(cal_data, dict) else None
            if isinstance(host_cal, dict) and isinstance(host_cal.get("fixed_cost_tokens"), int):
                fixed_cost_tokens = host_cal["fixed_cost_tokens"]
                calibrated = True
    elif fixed_cost_tokens is not None:
        calibrated = True

    if fixed_cost_tokens is None:
        fixed_cost_tokens = DEFAULT_HOST_LAUNCH_TOKENS[host]

    mock_model_calls = 0
    mock_tool_turns = 0
    with tempfile.TemporaryDirectory(prefix="dc-dryrun-") as tmp:
        tmp_path = Path(tmp)
        for idx, raw_tdir in enumerate(task_dirs):
            task = load_and_freeze_task(raw_tdir, repo_override=repo)
            for arm in (ARM_DC_NO_CONTEXT, ARM_DC_PATCH12):
                store = StateStore(tmp_path / f"dry_{idx}_{arm}.sqlite")
                disabled = {"researcher": ["context.find", "context.open"]} if arm == ARM_DC_NO_CONTEXT else None
                mock_prov = MockProvider()
                mock_prov.subscription_models = (resolved_model,)
                orch = Orchestrator(
                    dc_root,
                    store,
                    mock_prov,
                    live=False,
                    disabled_tools=disabled,
                    model_override=resolved_model,
                )
                run_id = orch.create(task.request, task.repo, held_out_paths=task.held_out_paths)
                orch.run(run_id)
                invs = store.invocations(run_id, 100000)
                mock_model_calls += len(invs)
                with sqlite3.connect(store.path) as conn:
                    mock_tool_turns += conn.execute(
                        "SELECT count(*) FROM tool_calls WHERE run_id=?", (run_id,)
                    ).fetchone()[0]

    direct_launches = len(task_dirs)
    total_launches_min = mock_model_calls + direct_launches
    extra_turns_max = max(len(task_dirs) * 6, mock_tool_turns + len(task_dirs) * 4)
    total_launches_max = total_launches_min + extra_turns_max
    return {
        "host": host,
        "model": resolved_model,
        "calibrated": calibrated,
        "fixed_cost_tokens": fixed_cost_tokens,
        "tasks": len(task_dirs),
        "mock_model_calls": mock_model_calls,
        "mock_tool_turns": mock_tool_turns,
        "direct_cli_launches": direct_launches,
        "estimated_min_tokens": fixed_cost_tokens * total_launches_min,
        "estimated_max_tokens": fixed_cost_tokens * total_launches_max,
    }


def _extract_quota_windows(qdata: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize agy usage --json (Gemini Models buckets) and Codex rate-limit windows."""
    windows: list[dict[str, Any]] = []

    def _add_window(name: str, entry: dict[str, Any]) -> None:
        rem_pct: float | None = None
        if isinstance(entry.get("remaining_fraction"), (int, float)):
            rem_pct = float(entry["remaining_fraction"]) * 100.0
        elif isinstance(entry.get("remaining_pct"), (int, float)):
            rem_pct = float(entry["remaining_pct"])
        elif isinstance(entry.get("remaining_percent"), (int, float)):
            rem_pct = float(entry["remaining_percent"])
        else:
            used = entry.get("usedPercent", entry.get("used_percent", entry.get("used_pct")))
            if isinstance(used, (int, float)):
                rem_pct = 100.0 - float(used)
        if rem_pct is not None:
            cap = entry.get("capacity_tokens", entry.get("limit_tokens"))
            windows.append(
                {
                    "name": name,
                    "remaining_pct": rem_pct,
                    "capacity_tokens": int(cap) if isinstance(cap, int) and cap > 0 else None,
                }
            )

    # 1. agy usage --json: Gemini Models buckets (5h, weekly)
    command = qdata.get("command")
    if isinstance(command, dict) and command.get("name") == "usage":
        data = command.get("data")
        groups = data.get("groups") if isinstance(data, dict) else None
        for group in groups if isinstance(groups, list) else ():
            if not isinstance(group, dict) or group.get("name") != "Gemini Models":
                continue
            entries = group.get("buckets")
            for bucket in entries if isinstance(entries, list) else ():
                if isinstance(bucket, dict) and bucket.get("window") in ("5h", "weekly"):
                    _add_window(f"Gemini Models/{bucket['window']}", bucket)

    buckets = qdata.get("buckets") if isinstance(qdata.get("buckets"), dict) else qdata
    gemini_bucket = buckets.get("Gemini Models") if isinstance(buckets, dict) else None
    if isinstance(gemini_bucket, dict):
        for wname, wentry in gemini_bucket.items():
            if isinstance(wentry, dict):
                _add_window(f"Gemini Models/{wname}", wentry)
    elif isinstance(qdata.get("models"), list):
        for item in qdata["models"]:
            if isinstance(item, dict) and (
                "Gemini" in str(item.get("label", "")) or "remaining_fraction" in item
            ):
                _add_window(str(item.get("label") or item.get("window") or "agy"), item)

    # 2. Codex rate-limit windows (rateLimitsByLimitId or rateLimits)
    rl_map = qdata.get("rateLimitsByLimitId") or qdata.get("rate_limits_by_limit_id")
    if isinstance(rl_map, dict):
        for limit_id, entry in rl_map.items():
            if isinstance(entry, dict):
                for wkey in ("primary", "secondary"):
                    if isinstance(entry.get(wkey), dict):
                        _add_window(f"{limit_id}/{wkey}", entry[wkey])
    rl_single = qdata.get("rateLimits") or qdata.get("rate_limits")
    if isinstance(rl_single, dict):
        for wkey in ("primary", "secondary"):
            if isinstance(rl_single.get(wkey), dict):
                _add_window(f"codex/{wkey}", rl_single[wkey])

    return windows


def _check_budget_and_quota(
    estimate: dict[str, Any],
    *,
    max_tokens: int | None,
    quota_before: dict[str, Any] | None,
    reserve_pct: float = 20.0,
) -> None:
    est_max = estimate["estimated_max_tokens"]
    if max_tokens is not None and est_max > max_tokens:
        raise ValueError(
            f"estimated live token range {estimate['estimated_min_tokens']}..{est_max} "
            f"exceeds --max-tokens {max_tokens}"
        )
    if quota_before and isinstance(quota_before.get("data"), dict):
        qdata = quota_before["data"]
        rem = qdata.get("remaining_tokens")
        if isinstance(rem, int) and est_max > rem:
            raise ValueError(
                f"estimated live token range {estimate['estimated_min_tokens']}..{est_max} "
                f"exceeds remaining quota window ({rem} tokens)"
            )
        used_pct = qdata.get("used_pct")
        if isinstance(used_pct, (int, float)) and (100.0 - float(used_pct)) < reserve_pct:
            raise ValueError(
                f"remaining quota window ({100.0 - float(used_pct):.1f}%) is below --reserve-pct {reserve_pct}%"
            )
        for win in _extract_quota_windows(qdata):
            projected = win["remaining_pct"]
            if win["capacity_tokens"]:
                projected -= (est_max / win["capacity_tokens"]) * 100.0
            if win["remaining_pct"] < reserve_pct or projected < reserve_pct:
                raise ValueError(
                    f"quota window {win['name']} ({win['remaining_pct']:.1f}% remaining, "
                    f"projected {projected:.1f}%) is below --reserve-pct {reserve_pct}%"
                )


def _known_tokens_from_record(rec: dict[str, Any]) -> int | None:
    usage = rec.get("usage") or {}
    if isinstance(usage.get("total_tokens"), int):
        return usage["total_tokens"]
    if isinstance(usage.get("input_tokens"), int) and isinstance(usage.get("output_tokens"), int):
        return usage["input_tokens"] + usage["output_tokens"]
    roles = rec.get("roles") or []
    known = [r["total_tokens"] for r in roles if isinstance(r.get("total_tokens"), int)]
    return sum(known) if known else None


def _summarize_arms(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_arm: dict[str, dict[str, Any]] = {}
    for arm in ALL_ARMS:
        arm_recs = [r for r in records if r.get("arm") == arm]
        attempts = len(arm_recs)
        accepted = sum(1 for r in arm_recs if (r.get("held_out") or {}).get("passed") is True)
        known_totals = [t for r in arm_recs if (t := _known_tokens_from_record(r)) is not None]
        total_observed_tokens = sum(known_totals) if known_totals else None
        cached_vals = [
            (r.get("usage") or {}).get("cached_tokens")
            for r in arm_recs
            if isinstance((r.get("usage") or {}).get("cached_tokens"), int)
        ]
        total_cached = sum(cached_vals) if cached_vals else None
        missing_usage_runs = sum(
            1
            for r in arm_recs
            if (r.get("usage") or {}).get("evidence_status") != "reported"
            or (r.get("usage") or {}).get("total_tokens") is None
        )
        unparseable = sum(int(r.get("unparseable_responses") or 0) for r in arm_recs)
        tokens_per_accepted = (
            round(total_observed_tokens / accepted, 2)
            if (accepted > 0 and total_observed_tokens is not None)
            else None
        )
        walls = [r["wall_time_s"] for r in arm_recs if isinstance(r.get("wall_time_s"), (int, float))]
        providers = sorted({str(r.get("provider")) for r in arm_recs if r.get("provider")})
        by_arm[arm] = {
            "attempts": attempts,
            "accepted_fixes": accepted,
            "acceptance_rate": round(accepted / attempts, 4) if attempts else None,
            "total_observed_tokens": total_observed_tokens,
            "total_observed_cached_tokens": total_cached,
            "tokens_per_accepted_fix": tokens_per_accepted,
            "missing_usage_runs": missing_usage_runs,
            "unparseable_responses": unparseable,
            "median_wall_time_s": round(statistics.median(walls), 4) if walls else None,
            "providers": providers,
        }
    return by_arm


def render_markdown_table(arm_summary: dict[str, dict[str, Any]]) -> str:
    lines = [
        "| Arm | Provider(s) | Accepted / Attempts | Total Observed Tokens | Cached Tokens | Tokens / Accepted Fix | Missing Usage Runs | Unparseable | Median Wall (s) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for arm in ALL_ARMS:
        s = arm_summary.get(arm, {})
        provs = ", ".join(s.get("providers") or []) or "none"
        acc = f"{s.get('accepted_fixes', 0)}/{s.get('attempts', 0)}"
        tot = str(s["total_observed_tokens"]) if s.get("total_observed_tokens") is not None else "null"
        cached = str(s["total_observed_cached_tokens"]) if s.get("total_observed_cached_tokens") is not None else "null"
        tpa = str(s["tokens_per_accepted_fix"]) if s.get("tokens_per_accepted_fix") is not None else "null"
        miss = str(s.get("missing_usage_runs", 0))
        unp = str(s.get("unparseable_responses", 0))
        wall = str(s["median_wall_time_s"]) if s.get("median_wall_time_s") is not None else "null"
        lines.append(f"| `{arm}` | {provs} | {acc} | {tot} | {cached} | {tpa} | {miss} | {unp} | {wall} |")
    return "\n".join(lines) + "\n"


def run_live_benchmark(
    dc_root: str | Path,
    task_dirs: list[str | Path],
    *,
    repo: str | Path | None = None,
    host: str = "codex",
    model: str | None = None,
    effort: str = "medium",
    provider_name: str = "host",
    provider_command: str | None = None,
    direct_cli_command: str | None = None,
    quota_command: str | None = None,
    output_dir: str | Path | None = None,
    live: bool = True,
    keep_worktrees: bool = False,
    max_tokens: int | None = None,
    calibration_file: str | Path | None = None,
    reserve_pct: float = 20.0,
) -> dict[str, Any]:
    """Run paired evaluation across the 3 arms with baseline rejection & fresh worktrees."""
    dc_root = Path(dc_root).resolve()
    resolved_model = model or DEFAULT_HOST_MODEL.get(host, "gpt-6.2-sol")
    if provider_name == "host":
        validate_host_model(host, resolved_model)

    out_dir = Path(output_dir).resolve() if output_dir else Path(tempfile.mkdtemp(prefix="dc-live-eval-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    freeze_dir = out_dir / "frozen_tasks"
    quota_cmd = _parse_command(quota_command)

    estimate = None
    if provider_name == "host" and task_dirs:
        estimate = estimate_live_run(
            dc_root,
            task_dirs,
            repo=repo,
            host=host,
            model=resolved_model,
            calibration_file=calibration_file,
        )
        print(
            f"Estimated live token range ({host}/{resolved_model}, "
            f"{'calibrated' if estimate['calibrated'] else 'default'} "
            f"{estimate['fixed_cost_tokens']} tok/launch, "
            f"{estimate['mock_model_calls']} mock calls, {estimate['mock_tool_turns']} mock tool turns): "
            f"{estimate['estimated_min_tokens']}..{estimate['estimated_max_tokens']}",
            flush=True,
        )
        initial_quota = _read_quota(quota_cmd, label="preflight")
        _check_budget_and_quota(
            estimate,
            max_tokens=max_tokens,
            quota_before=initial_quota,
            reserve_pct=reserve_pct,
        )

    records: list[dict[str, Any]] = []
    rejected_tasks: list[dict[str, Any]] = []

    for task_idx, raw_tdir in enumerate(task_dirs):
        task = load_and_freeze_task(raw_tdir, repo_override=repo, freeze_dir=freeze_dir)
        baseline_wt = out_dir / "worktrees" / f"{task.task_id}_baseline_{uuid.uuid4().hex[:8]}"
        try:
            _create_worktree(task.repo, task.starting_commit, baseline_wt)
            baseline_res = _run_command_in_worktree(task.verifier_command, baseline_wt, task_dir=task.task_dir)
        finally:
            _remove_worktree(task.repo, baseline_wt)

        if baseline_res["passed"]:
            rejected_tasks.append(
                {
                    "task_id": task.task_id,
                    "status": "rejected_baseline_pass",
                    "reason": "held-out verifier already passed at starting_commit",
                    "starting_commit": task.starting_commit,
                    "baseline_verifier": baseline_res,
                }
            )
            continue

        shift = task_idx % len(ALL_ARMS)
        arm_order = ALL_ARMS[shift:] + ALL_ARMS[:shift]

        for arm_pos, arm in enumerate(arm_order):
            wt_dir = out_dir / "worktrees" / f"{task.task_id}_{arm}_{uuid.uuid4().hex[:8]}"
            quota_before = _read_quota(quota_cmd, label="before")
            t0 = time.perf_counter()
            try:
                _create_worktree(task.repo, task.starting_commit, wt_dir)
                if arm == ARM_DIRECT_CLI:
                    arm_out = _run_direct_cli_arm(
                        task,
                        wt_dir,
                        host=host,
                        model=resolved_model,
                        effort=effort,
                        provider_name=provider_name,
                        direct_cli_command=direct_cli_command,
                    )
                else:
                    prov, prov_label = _build_dc_provider(
                        provider_name,
                        host=host,
                        model=resolved_model,
                        effort=effort,
                        worktree=wt_dir,
                        provider_command=provider_command,
                    )
                    state_path = out_dir / "state" / f"{task.task_id}_{arm}.sqlite"
                    arm_out = _run_daily_coder_arm(
                        dc_root,
                        task,
                        wt_dir,
                        arm=arm,
                        provider=prov,
                        provider_label=prov_label,
                        live=live and provider_name != "mock",
                        model=resolved_model,
                        state_path=state_path,
                    )
                wall_time_s = round(time.perf_counter() - t0, 4)
                diff_size = _measure_diff_size(wt_dir, task.starting_commit)
                visible_res = (
                    _run_command_in_worktree(task.visible_test_command, wt_dir, task_dir=task.task_dir)
                    if task.visible_test_command
                    else None
                )
                held_out_res = _run_command_in_worktree(task.verifier_command, wt_dir, task_dir=task.task_dir)
            finally:
                if not keep_worktrees:
                    _remove_worktree(task.repo, wt_dir)
            quota_after = _read_quota(quota_cmd, label="after")

            records.append(
                {
                    "task_id": task.task_id,
                    "arm": arm,
                    "arm_position": arm_pos,
                    "arm_order": list(arm_order),
                    "starting_commit": task.starting_commit,
                    "requested_model": resolved_model,
                    "requested_effort": effort,
                    "host": host,
                    "provider": arm_out["provider"],
                    "run_id": arm_out.get("run_id"),
                    "status": arm_out["status"],
                    "error": arm_out.get("error"),
                    "held_out": held_out_res,
                    "visible_tests": visible_res,
                    "diff_size": diff_size,
                    "usage": arm_out["usage"],
                    "roles": arm_out["roles"],
                    "retries": arm_out["retries"],
                    "repairs": arm_out["repairs"],
                    "unparseable_responses": arm_out.get("unparseable_responses", 0),
                    "wall_time_s": wall_time_s,
                    "packet_metrics": arm_out.get("packet_metrics") if arm == ARM_DC_PATCH12 else None,
                    "quota_before": quota_before,
                    "quota_after": quota_after,
                    "task_sha256": task.task_sha256,
                    "verifier_sha256": task.verifier_sha256,
                }
            )

    arm_summary = _summarize_arms(records)
    markdown = render_markdown_table(arm_summary)
    report = {
        "version": 2,
        "evidence_kind": "mock-paired" if provider_name == "mock" else "live",
        "created_at": time.time(),
        "config_hash": sha256_text(
            canonical_json(
                {
                    "default": load_json(dc_root / "config/default.json"),
                    "budgets": load_json(dc_root / "config/budgets.json"),
                    "models": load_json(dc_root / "config/models.json"),
                    "host": host,
                    "model": resolved_model,
                    "effort": effort,
                    "provider": provider_name,
                }
            )
        ),
        "model": resolved_model,
        "effort": effort,
        "host": host,
        "estimate": estimate,
        "rejected_tasks": rejected_tasks,
        "records": records,
        "summary": {
            "tasks_submitted": len(task_dirs),
            "tasks_rejected": len(rejected_tasks),
            "runs": len(records),
            "arms": arm_summary,
        },
        "markdown_table": markdown,
        "output_dir": str(out_dir),
    }
    jsonl_path = out_dir / "results.jsonl"
    jsonl_path.write_text(
        "".join(json.dumps(r, default=str) + "\n" for r in records),
        encoding="utf-8",
    )
    (out_dir / "report.md").write_text(markdown, encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return report
