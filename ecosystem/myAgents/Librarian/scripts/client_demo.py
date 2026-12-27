"""Real offline SDK client round trip."""
import asyncio
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from review.handoff.acceptance import fixture, HANDOFF
from librarian.adapter import connect, ContextRequest
from librarian.api import Librarian
from librarian.common import digest
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import init


async def exchange(root):
    async with connect("demo") as client:
        tools = [tool.name for tool in (await client.session.list_tools()).tools]
        assert "register_artifact" not in tools and "apply" not in tools
        status = await client.call("workspace_status")
        results = await client.call("search", query="relay retries")
        packet = await client.context(ContextRequest(task="Resume relay retries"))
        evidence = next(item for item in packet["evidence"] if item["source_type"] == "file")
        opened = await client.call("get_document", document_id=evidence["document_id"],
                                   revision_id=evidence["revision_id"], chunk_id=evidence["chunk_id"])
        assert opened["sha256"] == digest((root / opened["path"]).read_bytes())
        assert opened["quote"] == evidence["quote"] and status["generation"] == packet["generation"]
        assert results["hits"]
        print(f"Initialized stdio, listed {len(tools)} tools, retrieved context, "
              f"verified {opened['path']} and closed the session.")


def main():
    with TemporaryDirectory(prefix="librarian-client-") as temp:
        base = Path(temp).resolve()
        root = fixture(base)
        os.environ["LIBRARIAN_HOME"] = str(base / "state")
        init(root, "demo", policy_for())
        librarian = Librarian("demo")
        librarian.scan(True)
        handoff(librarian.ws, HANDOFF, "session01")
        librarian.project_root(".", HANDOFF["project"])
        librarian.grant_project(HANDOFF["project"], "default")
        asyncio.run(exchange(root))


if __name__ == "__main__":
    main()
