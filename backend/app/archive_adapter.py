import json
import os
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.shared.exceptions import MCPError

from .archive_domain import CAPABILITY_NAMES, LIVE_PROTOCOL_VERSION
from .archive_models import AppError
from .archive_store import Store

READ_TOOLS = {"catalogue_search", "record_metadata"}


class MCPAdapter:
    def __init__(self, store: Store, telemetry=None):
        self.store = store
        self.telemetry = telemetry

    @asynccontextmanager
    async def connect(self, actor: str, workspace: str):
        self.store.guard(actor, workspace)
        params = StdioServerParameters(
            command=sys.executable,
            cwd=Path(__file__).resolve().parent.parent,
            args=["-m", "app.archive_mcp", "--actor", actor, "--workspace", workspace,
                  "--trace", uuid.uuid4().hex],
            env={"DATABASE_URL": self.store.dsn,
                 "CURSOR_SIGNING_SECRET": os.environ["CURSOR_SIGNING_SECRET"],
                 "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
                 "LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"},
        )
        try:
            async with Client(params, read_timeout_seconds=8) as client:
                if client.protocol_version != LIVE_PROTOCOL_VERSION:
                    raise AppError("protocol_mismatch", "Archive MCP server negotiated an unapproved protocol version.", 502)
                yield client
        except (TimeoutError, OSError, MCPError) as error:
            raise AppError("dependency_unavailable", "Archive MCP server is unavailable; retry the search safely.", 503, True) from error

    async def invoke(self, client, actor: str, workspace: str, request_id: str,
                     name: str, arguments: dict, trace: str) -> dict:
        if name not in READ_TOOLS:
            raise AppError("permission_denied", "The archive host cannot invoke an unregistered capability.", 403)
        self.store.guard(actor, workspace, name)
        invocation_id = f"{request_id}:{name}:{uuid.uuid4().hex[:8]}"
        started = time.monotonic()
        outcome = "failed"
        try:
            if self.telemetry:
                with self.telemetry.tracer.start_as_current_span("mcp.tools.call") as span:
                    span.set_attribute("rpc.system", "jsonrpc")
                    span.set_attribute("rpc.method", "tools/call")
                    span.set_attribute("archive.operation", name)
                    span.set_attribute("archive.workspace_id", workspace)
                    result = await client.call_tool(name, arguments)
            else:
                result = await client.call_tool(name, arguments)
            if result.is_error:
                text = "\n".join(item.text for item in result.content if item.type == "text")
                try:
                    detail = json.loads(text)
                except json.JSONDecodeError as error:
                    raise AppError("provider_contract", "Archive MCP tool returned an invalid error object.", 502) from error
                raise AppError(detail.get("category", "provider_error"), detail.get("message", "Archive MCP request failed."),
                               int(detail.get("status", 502)), bool(detail.get("retryable", False)))
            if not isinstance(result.structured_content, dict):
                raise AppError("provider_contract", "Archive MCP tool returned no structured result.", 502)
            outcome = "completed"
            return result.structured_content
        finally:
            duration = round((time.monotonic() - started) * 1000)
            self.store.record_invocation(request_id, actor, workspace, invocation_id, name,
                                         outcome, duration, LIVE_PROTOCOL_VERSION, trace)
            if self.telemetry:
                self.telemetry.record_tool(name, outcome, duration)

    async def catalogue(self, actor: str, workspace: str) -> list[dict]:
        self.store.guard(actor, workspace)
        async with self.connect(actor, workspace) as client:
            tools = (await client.list_tools()).tools
            resources = (await client.list_resource_templates()).resource_templates
            prompts = (await client.list_prompts()).prompts
            found = [{"name": item.name, "kind": "tool", "description": item.description or "",
                      "input_schema": item.input_schema, "uri": None} for item in tools]
            found += [{"name": item.name, "kind": "resource", "description": item.description or "",
                       "input_schema": {}, "uri": str(item.uri_template)} for item in resources]
            found += [{"name": item.name, "kind": "prompt", "description": item.description or "",
                       "input_schema": {arg.name: "string" for arg in item.arguments or []}, "uri": None} for item in prompts]
            if {item["name"] for item in found} != set(CAPABILITY_NAMES):
                raise AppError("provider_contract", "Archive MCP discovery differs from the approved capability catalogue.", 502)
            enabled = self.store.capabilities(workspace)
            return [{**item, "id": item["name"], "side_effect": False,
                     "owner": "Digital Archives", "protocol_version": client.protocol_version}
                    for item in found if enabled.get(item["name"], False)]

    async def read_resource(self, actor: str, workspace: str, uri: str) -> dict:
        self.store.guard(actor, workspace)
        async with self.connect(actor, workspace) as client:
            result = await client.read_resource(uri)
            if len(result.contents) != 1 or not hasattr(result.contents[0], "text"):
                raise AppError("provider_contract", "Archive resource has an invalid representation.", 502)
            try:
                return json.loads(result.contents[0].text)
            except json.JSONDecodeError as error:
                raise AppError("provider_contract", "Archive resource returned invalid JSON.", 502) from error
