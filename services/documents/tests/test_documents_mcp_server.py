"""MCP contract of the regulatory-pdf server, through an in-memory MCP client."""

import asyncio
from pathlib import Path
from typing import Any

from mcp.client.client import Client
from mcp.types import ImageContent
from test_documents_pdf_tools import library

from documents.mcp_server import build_server

EXPECTED_TOOLS = {
    "open_document",
    "get_pdf_info",
    "get_table_of_contents",
    "get_page_text",
    "get_page_image",
    "search_text",
}


async def _session(tmp_path: Path, calls: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    results = []
    async with Client(build_server(library(tmp_path))) as client:
        for name, args in calls:
            results.append(await client.call_tool(name, args))
    return results


def test_tools_and_output_schemas(tmp_path: Path) -> None:
    async def run() -> dict[str, Any]:
        async with Client(build_server(library(tmp_path))) as client:
            return {t.name: t for t in (await client.list_tools()).tools}

    tools = asyncio.run(run())
    assert set(tools) == EXPECTED_TOOLS
    assert all(tools[n].output_schema for n in EXPECTED_TOOLS - {"get_page_image"})


def test_open_search_read_flow(tmp_path: Path) -> None:
    opened, *_ = asyncio.run(
        _session(tmp_path, [("open_document", {"url": "https://regulator.example/a.pdf"})])
    )
    doc = opened.structured_content["document_id"]
    search, text, image, bad = asyncio.run(
        _session(
            tmp_path,
            [
                ("search_text", {"document_id": doc, "query": "valeur limite d'emission"}),
                ("get_page_text", {"document_id": doc, "start_page": 3}),
                ("get_page_image", {"document_id": doc, "page": 3, "dpi": 72}),
                ("get_page_text", {"document_id": doc, "start_page": 999}),
            ],
        )
    )
    assert search.structured_content["pages_with_hits"] == [3]
    assert "3 mg/m3" in text.structured_content["pages"][0]["text"]
    assert isinstance(image.content[0], ImageContent)
    assert bad.is_error and "start_page" in str(bad.content[0])


def test_unknown_document_is_a_tool_error(tmp_path: Path) -> None:
    [result] = asyncio.run(_session(tmp_path, [("get_pdf_info", {"document_id": "f" * 64})]))
    assert result.is_error and "open_document" in str(result.content[0])
