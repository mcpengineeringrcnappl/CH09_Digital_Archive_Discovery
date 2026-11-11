import argparse
import json
import os

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import ToolAnnotations
from pydantic import JsonValue

from .archive_domain import (CAPABILITY_NAMES, archive_record, collection_record,
                             record_metadata as read_record_metadata, search_catalogue)
from .archive_models import AppError
from .archive_pagination import CursorCodec
from .archive_store import Store

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def build_server(store: Store, actor: str, workspace: str, codec: CursorCodec):
    store.guard(actor, workspace)
    server = MCPServer("Digital Archive Discovery", version="1.0.0",
                       instructions="Synthetic archive fixtures only. Search pages use opaque authorization-bound cursors; cache hints default to private. Do not infer access rights from routing metadata.")

    def safe_call(function, *args):
        try:
            return function(*args)
        except AppError as error:
            raise ToolError(json.dumps({"category": error.category, "message": error.message,
                                        "status": error.status, "retryable": error.retryable})) from error

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def catalogue_search(query: str, limit: int, cursor: str | None = None) -> dict[str, JsonValue]:
        """Search the scoped archive catalogue with bounded opaque cursor pagination and cache hints."""
        return safe_call(search_catalogue, actor, workspace, query, limit, cursor, codec)

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def record_metadata(record_id: str) -> dict[str, JsonValue]:
        """Read private, workspace-scoped record metadata with an explicit TTL cache hint."""
        return safe_call(read_record_metadata, actor, workspace, record_id)

    @server.resource("archive://{workspace_id}/collections/{collection_id}", name="archive_collection", mime_type="application/json")
    def archive_collection_resource(workspace_id: str, collection_id: str, context: Context) -> str:
        try:
            if workspace_id != workspace:
                raise AppError("permission_denied", "Collection workspace does not match the authorized session.", 403)
            return json.dumps(collection_record(actor, workspace_id, collection_id), default=str)
        except AppError as error:
            raise ResourceError(error.message) from error

    @server.resource("archive://{workspace_id}/records/{record_id}", name="archive_record", mime_type="application/json")
    def archive_record_resource(workspace_id: str, record_id: str, context: Context) -> str:
        try:
            if workspace_id != workspace:
                raise AppError("permission_denied", "Record workspace does not match the authorized session.", 403)
            return json.dumps(archive_record(actor, workspace_id, record_id), default=str)
        except AppError as error:
            raise ResourceError(error.message) from error

    @server.prompt(name="guided_archive_discovery")
    def guided_archive_discovery(query: str) -> str:
        """Return a reviewed archive research prompt, version 1.0."""
        store.guard(actor, workspace, "guided_archive_discovery")
        return ("Archive discovery workflow v1.0. Use bounded pages, pass nextCursor unchanged, "
                "retain record provenance and respect the private cache scope. Do not infer rights from metadata. "
                f"Synthetic search topic: {query}.")

    if len(CAPABILITY_NAMES) != 5:
        raise RuntimeError("Archive MCP registry does not match server declarations")
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--actor", choices=["demo-researcher", "demo-archivist", "demo-preservation", "demo-admin"], required=True)
    parser.add_argument("--workspace", choices=["archive-east", "archive-west"], required=True)
    parser.add_argument("--trace", required=True)
    args = parser.parse_args()
    store = Store(os.environ["DATABASE_URL"])
    store.initialize()
    codec = CursorCodec(os.environ["CURSOR_SIGNING_SECRET"])
    server = build_server(store, args.actor, args.workspace, codec)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
