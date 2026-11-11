from typing import TypedDict

from langchain.tools import tool
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import JsonValue

from .archive_adapter import MCPAdapter
from .archive_domain import LIVE_PROTOCOL_VERSION
from .archive_models import AppError


class ArchiveState(TypedDict):
    page: dict[str, JsonValue]
    featured: dict[str, JsonValue]
    steps: list[str]
    result: dict[str, JsonValue]


class ArchiveDiscoveryAgent:
    """Fixed, provenance-first archive search workflow with private cache hints."""

    def __init__(self, adapter: MCPAdapter):
        self.adapter = adapter

    async def run(self, actor: str, workspace: str, query: str, limit: int,
                  cursor: str | None, request_id: str, trace: str) -> dict:
        async with self.adapter.connect(actor, workspace) as client:
            await client.get_prompt("guided_archive_discovery", {"query": query})

            @tool
            async def archive_read_tool(name: str, arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
                """Invoke a registered archive read capability through the scoped MCP session."""
                if name not in {"catalogue_search", "record_metadata"}:
                    raise AppError("permission_denied", "The archive workflow cannot invoke unregistered capabilities.", 403)
                return await self.adapter.invoke(client, actor, workspace, request_id, name, arguments, trace)

            async def search(state: ArchiveState):
                page = await archive_read_tool.ainvoke({"name": "catalogue_search", "arguments": {
                    "query": query, "limit": limit, "cursor": cursor,
                }})
                return {"page": page, "steps": [*state["steps"], "catalogue_page"]}

            async def metadata(state: ArchiveState):
                first = state["page"].get("records", [])
                if not isinstance(first, list) or not first:
                    return {"featured": {}, "steps": [*state["steps"], "record_metadata_skipped"]}
                record_id = first[0].get("record_id") if isinstance(first[0], dict) else None
                if not isinstance(record_id, str):
                    raise AppError("provider_contract", "Catalogue record is missing its stable record ID.", 502)
                detail = await archive_read_tool.ainvoke({"name": "record_metadata", "arguments": {"record_id": record_id}})
                return {"featured": detail, "steps": [*state["steps"], "featured_record_metadata"]}

            def compose(state: ArchiveState):
                page = state["page"]
                featured = state["featured"]
                documents = [Document(page_content=str(item), metadata={"source": item.get("uri", "")})
                             for item in page.get("records", []) if isinstance(item, dict)]
                prompt = ChatPromptTemplate.from_messages([
                    ("system", "Use synthetic archive metadata only. Respect rights fields; do not infer permission from search ranking."),
                    ("human", "Summarize archive search results for query {query} with result count {count}."),
                ])
                formatted = prompt.invoke({"query": query, "count": len(documents)})
                if len(formatted.to_messages()) != 2:
                    raise AppError("provider_contract", "Archive search context is invalid.", 502)
                result = {"query": query, "page": page, "featured_record": featured,
                          "workflow_steps": [*state["steps"], "compose_archive_page"],
                          "protocol_version": LIVE_PROTOCOL_VERSION,
                          "limitations": "Synthetic catalogue metadata only. Rights and access conditions must be verified with the owning archive."}
                return {"result": result}

            graph = StateGraph(ArchiveState)
            graph.add_node("catalogue_search", search)
            graph.add_node("record_metadata", metadata)
            graph.add_node("compose_archive_page", compose)
            graph.add_edge(START, "catalogue_search")
            graph.add_edge("catalogue_search", "record_metadata")
            graph.add_edge("record_metadata", "compose_archive_page")
            graph.add_edge("compose_archive_page", END)
            with tracing_context(enabled=False):
                result = await graph.compile().ainvoke({"page": {}, "featured": {}, "steps": [], "result": {}}, config={"recursion_limit": 6})
            return result["result"]
