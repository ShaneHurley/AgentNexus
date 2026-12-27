"""Transport adapter for a host that can launch a local MCP client."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .common import Error


@dataclass(frozen=True)
class ContextRequest:
    task: str
    recipe: str = "continuation"
    budget: int = 8192
    meter: str = "bytes"
    project: str | None = None
    generation: int | None = None


class LibrarianClient:
    def __init__(self, session: ClientSession, workspace: str):
        self.session, self.workspace = session, workspace

    async def call(self, tool: str, **arguments) -> dict:
        result = await self.session.call_tool(tool, {"workspace_id": self.workspace, **arguments})
        data = result.structuredContent or {}
        if result.isError:
            code = data.get("code", "UNAVAILABLE")
            raise Error(code if code in Error.exits else "UNAVAILABLE",
                        data.get("message", "Local Librarian request failed"))
        return data

    async def context(self, request: ContextRequest) -> dict:
        args = {"task": request.task, "recipe": request.recipe,
                "budget": request.budget, "meter": request.meter}
        if request.project is not None:
            args["project"] = request.project
        if request.generation is not None:
            args["generation"] = request.generation
        return await self.call("build_context", **args)

    async def lookup(self, query: str, **arguments) -> dict:
        return await self.call("lookup", query=query, **arguments)

    async def history_search(self, project: str, query: str, *, limit: int = 20) -> dict:
        return await self.call("history_search", project=project, query=query, limit=limit)

    async def history_show(self, project: str, version_id: str) -> dict:
        return await self.call("history_show", project=project, version_id=version_id)

    async def history_diff(self, project: str, from_version_id: str, to_version_id: str) -> dict:
        return await self.call("history_diff", project=project,
                               from_version_id=from_version_id, to_version_id=to_version_id)

    async def docs_status(self, project: str | None = None) -> dict:
        args = {"project": project} if project is not None else {}
        return await self.call("docs_status", **args)


@asynccontextmanager
async def connect(workspace: str, *, allow_register=False, principal="default",
                  python=sys.executable) -> AsyncIterator[LibrarianClient]:
    args = ["-m", "librarian", "serve", "--workspace", workspace, "--transport", "stdio"]
    if principal != "default":
        args.extend(["--principal", principal])
    if allow_register:
        args.append("--allow-register")
    env = {key: os.environ[key] for key in ("LIBRARIAN_HOME", "TIKTOKEN_CACHE_DIR") if key in os.environ}
    params = StdioServerParameters(command=python, args=args, env=env)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield LibrarianClient(session, workspace)
