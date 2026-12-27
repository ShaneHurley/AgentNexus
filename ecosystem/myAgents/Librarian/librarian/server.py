"""Workspace-pinned local MCP server using the official SDK."""
import asyncio
import logging

import jsonschema
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import privacy, scope, search, store
from .api import Librarian
from .common import Error, packed, require
from .context import RECIPES

ID = {"type": "string", "minLength": 1, "maxLength": 64}
QUERY = {"type": "string", "minLength": 1, "maxLength": 512}
PROJECT = {"type": "string", "minLength": 1, "maxLength": 128}
BUDGET = {"type": "integer", "minimum": 1024, "maximum": 65536}
GENERATION = {"type": "integer", "minimum": 0}
METER = {"enum": ["bytes", "tokens"]}
LOOKUP_MODES = ["auto", "exact", "reuse", "resume", "related", "compare", "history"]
HOST_GRANTEE = "default"
SCOPED_READS = {
    "search", "get_document", "get_project_map", "get_related",
    "build_context", "expand_context", "docs_status", "check_task",
}
GRANTEE_PARAM_TOOLS = {"build_context", "expand_context", "search", "get_document", "get_project_map", "get_related", "lookup"}
HISTORY_READS = {"history_search", "history_show", "history_diff"}


def schema(required=None, optional=None):
    required, optional = required or {}, optional or {}
    return {"type": "object", "properties": {"workspace_id": ID, **required, **optional},
            "required": ["workspace_id", *required], "additionalProperties": False}


def tools_for(allow_register):
    tools = {
        "workspace_status": ("Read workspace progress and policy", schema()),
        "job_status": ("Read scan or registration job progress", schema({"job_id": ID})),
        "search": ("Search indexed excerpts and verify source hashes", schema(
            {"query": QUERY}, {"limit": {"type": "integer", "minimum": 1, "maximum": 100},
                               "generation": GENERATION, "project": PROJECT,
                               "authority": ID, "status_filter": ID})),
        "lookup": ("Scoped multi-mode repository lookup", schema(
            {"query": QUERY},
            {"mode": {"enum": LOOKUP_MODES},
             "limit": {"type": "integer", "minimum": 1, "maximum": 100},
             "generation": GENERATION, "project": PROJECT, "authority": ID,
             "cursor": {"type": "string", "maxLength": 1024},
             "direction": {"enum": ["outbound", "inbound", "both"]},
             "max_hops": {"type": "integer", "minimum": 1, "maximum": 4},
             "document_id": ID, "revision_id": ID, "compare_with": QUERY,
             "budget": BUDGET, "meter": METER})),
        "get_document": ("Open a verified source excerpt", schema(
            {"document_id": ID, "revision_id": ID},
            {"chunk_id": ID, "generation": GENERATION, "project": PROJECT})),
        "get_project_map": ("Read a logical catalog page", schema(
            optional={"topic": ID, "cursor": {"type": "string", "maxLength": 1024},
                      "project": PROJECT})),
        "get_related": ("Find exact copies and reviewed relationships", schema(
            {"document_id": ID},
            {"edge_types": {"type": "array", "items": ID, "maxItems": 6}, "project": PROJECT})),
        "build_context": ("Compile a bounded packet from attributable evidence", schema(
            {"task": QUERY, "recipe": {"enum": list(RECIPES)}, "budget": BUDGET},
            {"generation": GENERATION, "meter": METER, "project": PROJECT})),
        "expand_context": ("Fetch further evidence for a pinned packet", schema(
            {"packet_id": ID, "focus": QUERY, "additional_budget": BUDGET})),
        "check_task": ("Revalidate a task just before acting on it. Grants no authorization", schema(
            {"project": PROJECT, "task_id": ID, "event_id": ID})),
        "history_search": ("Search redacted project Markdown history", schema(
            {"project": PROJECT, "query": QUERY},
            {"limit": {"type": "integer", "minimum": 1, "maximum": 100}})),
        "history_show": ("Read a historical Markdown version", schema(
            {"project": PROJECT, "version_id": ID})),
        "history_diff": ("Compute mechanical diff between two historical versions", schema(
            {"project": PROJECT, "from_version_id": ID, "to_version_id": ID})),
        "docs_status": ("Read managed documentation publication status", schema(
            optional={"project": PROJECT})),
    }
    if allow_register:
        tools["propose_reorganization"] = ("Preview filing changes within the configured inbox", schema(
            {"scope": {"type": "string", "minLength": 1, "maxLength": 4096}}))
        tools["register_artifact"] = ("Queue registration for an existing workspace file", schema(
            {"relative_path": {"type": "string", "minLength": 1, "maxLength": 4096},
             "metadata": {"type": "object", "additionalProperties": False, "properties": {
                 "project": PROJECT, "producer": QUERY, "task": QUERY, "status": ID,
                 "artifact_id": ID, "refs": {"type": "array", "maxItems": 20,
                                            "items": {"type": "string", "maxLength": 4096}}}},
             "idempotency_key": PROJECT}))
    return {name: types.Tool(name=name, description=description, inputSchema=specification)
            for name, (description, specification) in tools.items()}


def error_result(code, message, **details):
    safe_message = privacy.sanitize_log(str(message))
    value = {"code": code, "message": safe_message, "retryable": code in Error.retryable_codes}
    for key, val in details.items():
        if key not in value and val is not None:
            value[key] = privacy.sanitize_log(val) if isinstance(val, str) else val
    return types.CallToolResult(isError=True, structuredContent=value,
                                content=[types.TextContent(type="text", text=packed(value))])


def _filter_mcp_result(ws, result, project_id=None, *, grantee=HOST_GRANTEE, permission="read"):
    if not isinstance(result, dict):
        return result
    orig_omissions = result.get("omissions")
    is_dict_omissions = isinstance(orig_omissions, dict)
    payload = dict(result)
    if is_dict_omissions:
        payload["omissions"] = []
    with ws.database() as db:
        gen = store.current(db)
        filtered = privacy.filter_output(
            payload, surface="mcp", db=db, generation=gen,
            project_id=project_id, policy=ws.policy, grantee=grantee, scope=permission,
        )
    if is_dict_omissions and isinstance(filtered, dict):
        privacy_om = filtered.get("omissions") or []
        filtered["omissions"] = orig_omissions
        if privacy_om:
            filtered["privacy_omissions"] = privacy_om
    return filtered


def _packet_project(db, packet_id) -> str | None:
    if not packet_id or not scope._has_table(db, "packet_scope"):
        return None
    row = db.execute("SELECT body FROM packet_scope WHERE id=?", (packet_id,)).fetchone()
    if not row:
        return None
    import json as _json
    try:
        return _json.loads(row["body"]).get("project")
    except (ValueError, TypeError, AttributeError):
        return None


def _host_scope(db, name, params, grantee=HOST_GRANTEE):
    """Bind the stdio capability to one grant principal ("default" unless serve --principal says otherwise).

    An empty grant table grants nothing. The local operator recovers a legacy
    workspace with ``librarian grant-project <project> default``.
    """
    current = store.current(db)
    epoch = store.current_policy_epoch(db)
    require(scope._has_table(db, "project_grants"), "UNAVAILABLE", "Project grants are unavailable")
    require(db.execute("SELECT 1 FROM project_grants LIMIT 1").fetchone(), "DENIED",
            "No project grants exist. On this machine run: "
            f"librarian grant-project <project> {grantee} --workspace <workspace> "
            "(if no project is listed, first name the whole folder with: "
            "librarian project-root . <project> --workspace <workspace>)")
    pinned, _ = search.selected_generation(db, params.get("generation"))
    project = params.get("project")
    if project is not None:
        project = scope.explicit_project(db, pinned, project)
        allowed_scopes = ("read", "history") if name in HISTORY_READS else ("read",)
        require(any(scope.check_project_grant(
            db, project, grantee=grantee, scope=permission
        )["allowed"] for permission in allowed_scopes), "DENIED", "Access denied by current project grant")
    if name == "expand_context" and project is None:
        pkt_id = params.get("packet_id")
        pkt_proj = _packet_project(db, pkt_id)
        if pkt_proj:
            scope.require_project_grant(db, pkt_proj, grantee=grantee, scope="read")
        else:
            has_pkt = bool(
                pkt_id
                and scope._has_table(db, "packet_scope")
                and db.execute("SELECT 1 FROM packet_scope WHERE id=?", (pkt_id,)).fetchone()
            )
            require(has_pkt, "DENIED", "Packet project cannot be resolved")
            projects = scope.canonical_projects(db, pinned) | scope.canonical_projects(db, current)
            require(projects and all(scope.check_project_grant(
                db, p, grantee=grantee
            )["allowed"] for p in projects), "DENIED",
                    "This operation requires read access to the workspace")
        return current, grantee, epoch
    if name in {"build_context", "docs_status"} and project is None:
        projects = scope.canonical_projects(db, pinned) | scope.canonical_projects(db, current)
        require(projects and all(scope.check_project_grant(
            db, p, grantee=grantee
        )["allowed"] for p in projects), "DENIED",
                "This operation requires read access to the workspace")
        return current, grantee, epoch
    # Registration is checked per project in jobs.registration and again when applied.
    if name in SCOPED_READS or name in HISTORY_READS or name in {"lookup", "register_artifact"}:
        return current, grantee, epoch
    if name not in HISTORY_READS:
        projects = scope.canonical_projects(db, pinned) | scope.canonical_projects(db, current)
        require(projects and all(scope.check_project_grant(
            db, project, grantee=grantee
        )["allowed"] for project in projects), "DENIED",
                "This operation requires read access to the workspace")
    return current, None, epoch


def _resolved_checked_projects(db, name, params, pinned, current_g) -> tuple[str, ...]:
    if not scope._has_table(db, "project_grants") or not db.execute(
        "SELECT 1 FROM project_grants LIMIT 1"
    ).fetchone():
        return ()
    project = params.get("project")
    if project is not None:
        return (scope.explicit_project(db, pinned, project),)
    if name == "expand_context":
        pkt_proj = _packet_project(db, params.get("packet_id"))
        return (pkt_proj,) if pkt_proj else ()
    if name in {"build_context", "docs_status"} or (name not in SCOPED_READS and name not in {"lookup", "register_artifact"} and name not in HISTORY_READS):
        projects = scope.canonical_projects(db, pinned) | scope.canonical_projects(db, current_g)
        return tuple(sorted(projects))
    return ()


def _checked_result(ws, value, *, checked_generation, checked_epoch, grantee=None,
                    project_id=None, tool_name=None, checked_projects=None):
    result = _filter_mcp_result(ws, value, project_id=project_id, grantee=grantee or HOST_GRANTEE,
                                permission="history" if tool_name in HISTORY_READS else "read")
    projects_to_check = (
        tuple(checked_projects)
        if checked_projects is not None
        else ((project_id,) if project_id else ())
    )
    if not projects_to_check and tool_name == "expand_context" and isinstance(value, dict) and value.get("project"):
        projects_to_check = (value["project"],)
    with ws.database() as db:
        require(store.current(db) == checked_generation, "STALE",
                "Workspace changed during the read")
        require(store.current_policy_epoch(db) == checked_epoch, "DENIED",
                "Policy changed during the read")
        if grantee is not None and projects_to_check:
            allowed_scopes = ("read", "history") if tool_name in HISTORY_READS else ("read",)
            for target_proj in projects_to_check:
                require(any(scope.check_project_grant(
                    db, target_proj, grantee=grantee, scope=permission
                )["allowed"] for permission in allowed_scopes), "DENIED", "Access denied by current project grant")
    return result


def _call_tool_sync(workspace, name, arguments, *, allow_register=False, principal=HOST_GRANTEE):
    exposed = tools_for(allow_register)
    require(name in exposed, "DENIED", "Tool is outside the server capability")
    jsonschema.validate(arguments, exposed[name].inputSchema)
    require(arguments["workspace_id"] == workspace, "DENIED", "Server is pinned to another workspace")
    params = {field: value for field, value in arguments.items() if field != "workspace_id"}
    if name == "expand_context":
        params["budget"] = params.pop("additional_budget")

    librarian = Librarian(workspace)
    with librarian.ws.database() as db, store.transaction(db):
        checked_generation, grantee, checked_epoch = _host_scope(db, name, params, principal)
        pinned, _ = search.selected_generation(db, params.get("generation"))
        checked_projects = _resolved_checked_projects(db, name, params, pinned, checked_generation)
    if grantee is not None and name in GRANTEE_PARAM_TOOLS:
        params["grantee"] = grantee

    def checked_result(value):
        return _checked_result(
            librarian.ws, value,
            checked_generation=checked_generation,
            checked_epoch=checked_epoch,
            grantee=grantee,
            project_id=params.get("project"),
            tool_name=name,
            checked_projects=checked_projects,
        )

    if name == "history_search":
        res = librarian.history_search(
            params["project"], params["query"],
            limit=params.get("limit", 20), surface="mcp", grantee=principal,
        )
        return checked_result(res)
    if name == "history_show":
        res = librarian.history_show(params["project"], params["version_id"], surface="mcp", grantee=principal)
        return checked_result(res)
    if name == "history_diff":
        res = librarian.history_diff(
            params["project"], params["from_version_id"], params["to_version_id"],
            surface="mcp", grantee=principal,
        )
        return checked_result(res)
    if name == "docs_status":
        res = librarian.docs_status(project_id=params.get("project"))
        return checked_result(res)
    if name == "lookup" and params.get("budget") is not None:
        filtered_cache = {}

        def filter_once(value):
            if isinstance(value, dict):
                key = (
                    id(value),
                    "suggestions" in value,
                    len(value.get("suggestions") or ()),
                    value.get("omitted_suggestions"),
                    len(value.get("hits") or ()),
                    value.get("omitted_for_budget"),
                    tuple(value.get("gaps") or ()),
                )
            else:
                key = id(value)
            if key not in filtered_cache:
                filtered_cache.clear()
                filtered_cache[key] = checked_result(value)
            return filtered_cache[key]

        def tool_result(value):
            filtered = filter_once(value)
            return types.CallToolResult(
                structuredContent=filtered,
                content=[types.TextContent(type="text", text=packed(filtered))],
            )

        res = librarian.lookup(**params, _response=lambda result: tool_result(result).model_dump(
            mode="json", by_alias=True, exclude_none=True
        ))
        return tool_result(res)
    dispatch = {"workspace_status": librarian.status, "job_status": librarian.job_status,
                "search": librarian.search, "lookup": librarian.lookup,
                "get_document": librarian.get, "get_project_map": librarian.project_map,
                "get_related": librarian.related, "build_context": librarian.context,
                "expand_context": librarian.expand,
                "propose_reorganization": librarian.organize,
                "register_artifact": librarian.register,
                "check_task": librarian.check_task}
    if name == "register_artifact":
        params["grantee"] = principal
    res = dispatch[name](**params)
    return checked_result(res)


async def _serve(workspace, allow_register, principal):
    server = Server("nexus-librarian")
    exposed = tools_for(allow_register)

    @server.list_tools()
    async def list_tools():
        return list(exposed.values())

    @server.call_tool(validate_input=False)
    async def call(name, arguments):
        try:
            # The application takes its own snapshot/transaction on a worker thread.
            return await asyncio.to_thread(_call_tool_sync, workspace, name, arguments, allow_register=allow_register,
                                           principal=principal)
        except jsonschema.ValidationError:
            return error_result("INVALID", "Tool inputs do not match its schema")
        except Error as error:
            return error_result(error.code, str(error), **error.details)
        except Exception:
            return error_result("UNAVAILABLE", "The local operation could not be completed")

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def serve(workspace, allow_register=False, principal=HOST_GRANTEE):
    from . import backup, store
    ws = store.Workspace(workspace)
    backup.require_not_quarantined(ws, "mcp_serve")
    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    require(principal and principal != "*", "INVALID", "Give --principal a name, not *")
    asyncio.run(_serve(workspace, allow_register, principal))
