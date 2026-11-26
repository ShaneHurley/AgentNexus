"""Network-disabled Docker verification with no implicit pulls or host mounts."""
from __future__ import annotations

import re
import shutil
import subprocess
import uuid
import time

from ..errors import require
from .base import execute_argv


def probe(image, *, deadline=None):
    def budget():
        remaining = 10 if deadline is None else min(10,deadline-time.time())
        require(remaining > 0,"BUDGET_EXHAUSTED","Worker readiness deadline expired")
        return remaining
    require(isinstance(image, str) and re.fullmatch(r"[a-zA-Z0-9./_:-]+@sha256:[a-f0-9]{64}", image), "IMAGE_PIN", "Expected a digest-pinned image")
    require(shutil.which("docker"), "WORKER_UNAVAILABLE", "Docker executable is unavailable")
    context = subprocess.run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, timeout=budget(), text=True)
    endpoint = context.stdout.strip()
    require(context.returncode == 0 and endpoint.startswith("unix://") and len(endpoint) < 1000, "WORKER_CONTEXT", "This worker supports an explicitly observed local Unix Docker endpoint only")
    result = subprocess.run(["docker", "--host", endpoint, "image", "inspect", image], capture_output=True, timeout=budget())
    require(result.returncode == 0, "WORKER_UNAVAILABLE", "Pinned Docker image is unavailable locally; no automatic pull")
    return {"image": image, "available": True, "network": "none", "probe": "image metadata only", "endpoint": endpoint}


def run(check, directory, *, cancelled=lambda: False, deadline=None, readonly_inputs=False, output_paths=()):
    image = check["environment"]["image"]
    observation = probe(image) if deadline is None else probe(image,deadline=deadline)
    require("," not in str(directory), "WORKER_PATH", "Docker bind path contains an unsupported comma")
    name = "mark2-" + uuid.uuid4().hex
    argv = ["docker", "--host", observation["endpoint"], "run", "--pull=never", "--rm", "--name", name, "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=128", "--memory=1g", "--cpus=2",
            "--tmpfs", "/tmp:rw,nosuid,size=128m", "--mount", "type=bind,src=" + str(directory) + ",dst=/workspace" + (",readonly" if readonly_inputs else ""),
            "--workdir", "/workspace" + ("/" + check["cwd"] if check["cwd"] != "." else ""), image, *check["argv"]]
    if readonly_inputs:
        from ..util import confined
        mounts=[]
        for path in output_paths:
            require("," not in path,"WORKER_PATH","Output mount path contains an unsupported comma")
            target=confined(directory,path)
            require(target.is_file(),"PROBE_EFFECT","Disposable writable mount must be a prepared regular file")
            mounts += ["--mount","type=bind,src="+str(target)+",dst=/workspace/"+path]
        # Docker options precede the image and the exact approved command.
        index=argv.index(image)
        argv[index:index]=mounts
    timeout=check["timeout_seconds"] if deadline is None else min(check["timeout_seconds"],deadline-time.time())
    require(timeout > 0,"BUDGET_EXHAUSTED","Execution deadline expired during worker readiness")
    try:
        return execute_argv(argv, directory, timeout, cancelled=cancelled)
    finally:
        # CLI termination does not imply container termination. Preserve no live worker.
        subprocess.run(["docker", "--host", observation["endpoint"], "rm", "--force", name], capture_output=True, timeout=10)
