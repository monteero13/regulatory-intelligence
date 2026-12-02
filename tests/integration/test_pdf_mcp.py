"""regulatory-pdf MCP server container (ADR 0013) over streamable HTTP.

Run: docker compose --profile test up -d --build
     uv run --env-file .env pytest -m integration tests/integration/test_pdf_mcp.py -v
"""

import asyncio
from typing import Any

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp.types import CallToolResult, ImageContent

pytestmark = pytest.mark.integration

URL = "http://localhost:8005/mcp"
FRENCH_PDF = "http://fixture-site/docs/arrete-2026-14-fr.pdf"


async def _calls(*calls: tuple[str, dict[str, Any]]) -> list[CallToolResult]:
    async with (
        create_mcp_http_client() as http,
        streamable_http_client(URL, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        results: list[CallToolResult] = []
        for name, args in calls:
            if "document_id" in args and args["document_id"] is None:
                args = {**args, "document_id": results[0].structured_content["document_id"]}
            results.append(await session.call_tool(name, args))
        return results


def test_open_search_read_and_render_through_http() -> None:
    opened, search, text, image = asyncio.run(
        _calls(
            ("open_document", {"url": FRENCH_PDF}),
            ("search_text", {"document_id": None, "query": "chaudieres a gaz"}),
            ("get_page_text", {"document_id": None, "start_page": 3, "max_chars": 500}),
            ("get_page_image", {"document_id": None, "page": 3, "dpi": 72}),
        )
    )
    assert opened.structured_content["page_count"] == 3
    assert search.structured_content["pages_with_hits"] == [2, 3]
    page = text.structured_content["pages"][0]
    assert "3 mg/m3" in page["text"] and len(page["text"]) <= 500
    assert isinstance(image.content[0], ImageContent)


def test_internal_hosts_are_blocked() -> None:
    [result] = asyncio.run(_calls(("open_document", {"url": "http://mongodb:27017/x.pdf"})))
    assert result.is_error and "non-public" in str(result.content[0])


def test_foreign_host_header_is_rejected() -> None:
    # DNS-rebinding protection: only the configured Host headers are accepted.
    response = httpx.post(
        URL,
        headers={
            "Host": "evil.example",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        timeout=10,
    )
    assert response.status_code in (403, 421)
