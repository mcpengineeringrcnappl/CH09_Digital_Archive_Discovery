import os
import sys
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from app.archive_domain import LIVE_PROTOCOL_VERSION
from app.archive_store import Store


def params(actor="demo-researcher", workspace="archive-east"):
    return StdioServerParameters(command=sys.executable,
                                 cwd=Path(__file__).resolve().parents[1],
                                 args=["-m", "app.archive_mcp", "--actor", actor, "--workspace", workspace,
                                       "--trace", "archive-protocol-test"],
                                 env={"DATABASE_URL": os.environ["DATABASE_URL"],
                                      "CURSOR_SIGNING_SECRET": os.environ["CURSOR_SIGNING_SECRET"],
                                      "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"})


@pytest.mark.asyncio
async def test_official_sdk_archive_search_resources_prompt_and_cache_hints():
    Store(os.environ["DATABASE_URL"]).initialize()
    async with Client(params(), read_timeout_seconds=8) as client:
        assert client.protocol_version == LIVE_PROTOCOL_VERSION
        tools = (await client.list_tools()).tools
        assert {tool.name for tool in tools} == {"catalogue_search", "record_metadata"}
        first = await client.call_tool("catalogue_search", {"query": "weather", "limit": 4})
        assert first.is_error is False
        assert first.structured_content["ttlMs"] == 0
        assert first.structured_content["cacheScope"] == "private"
        assert first.structured_content["nextCursor"]
        metadata = await client.call_tool("record_metadata", {"record_id": first.structured_content["records"][0]["record_id"]})
        assert metadata.structured_content["cacheScope"] == "private"
        assert metadata.structured_content["ttlMs"] == 30000
        assert any(item.name == "archive_collection" for item in (await client.list_resource_templates()).resource_templates)
        assert any(item.name == "guided_archive_discovery" for item in (await client.list_prompts()).prompts)
        resource = await client.read_resource("archive://archive-east/records/ARC-E-0001")
        assert "ARC-E-0001" in resource.contents[0].text
        prompt = await client.get_prompt("guided_archive_discovery", {"query": "weather"})
        assert prompt.messages


@pytest.mark.asyncio
async def test_archive_resource_cannot_cross_workspace():
    async with Client(params(actor="demo-researcher"), read_timeout_seconds=8) as client:
        with pytest.raises(Exception):
            await client.read_resource("archive://archive-west/records/ARC-W-0001")
