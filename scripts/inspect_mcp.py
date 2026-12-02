"""List the tools a remote MCP server exposes (read-only: initialize + list_tools).

Used to document a server's real contract before writing its adapter (CLAUDE.md §6).

    uv run --env-file .env python scripts/inspect_mcp.py > docs/contracts/knowledge-mcp-tools.json

Env: KNOWLEDGE_MCP_URL (required), KNOWLEDGE_MCP_TOKEN (optional, sent as Bearer).
"""

import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client  # exported via its __all__


async def inspect(url: str, token: str | None) -> dict[str, object]:
    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with (
        create_mcp_http_client(headers=headers) as http,
        streamable_http_client(url, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        init = await session.initialize()
        tools = await session.list_tools()
        return {
            "server": init.server_info.model_dump(mode="json", exclude_none=True),
            "protocol_version": init.protocol_version,
            "tools": [t.model_dump(mode="json", exclude_none=True) for t in tools.tools],
        }


def main() -> int:
    url = os.environ.get("KNOWLEDGE_MCP_URL")
    if not url:
        print("KNOWLEDGE_MCP_URL is not set", file=sys.stderr)
        return 1
    result = asyncio.run(inspect(url, os.environ.get("KNOWLEDGE_MCP_TOKEN") or None))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
