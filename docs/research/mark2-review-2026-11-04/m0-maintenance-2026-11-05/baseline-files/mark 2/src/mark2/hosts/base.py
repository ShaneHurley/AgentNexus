"""Host observations do not broaden core authority."""
import platform

from ..contracts import validate
from ..util import now


def capabilities(host_id, version=None):
    values = {name: {"status": "unknown", "source": "not probed in this host session", "probe_ref": None}
              for name in ("repository_tools", "structured_result", "model_effort", "native_delegates", "concurrency", "hooks", "approval", "isolation", "persistence", "cancel", "resume", "wake", "auth", "billing", "quota")}
    for name in ("resume", "wake"):
        values[name] = {"status": "manual", "source": "Mark 2 CLI checkpoint/resume; no scheduler bridge installed", "probe_ref": None}
    return validate({"schema": "host-capabilities/v1", "host_id": host_id, "version": version, "os": platform.system(), "observed_at": now(), "capabilities": values})
