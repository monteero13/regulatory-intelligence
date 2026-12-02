"""Playwright MCP adapter (HTTP transport). Contract: docs/contracts/playwright-mcp-tools.json.

Verified against mcr.microsoft.com/playwright/mcp:v0.0.86 (ADR 0009). The server declares no
output schemas: results are Markdown text (plus an image for screenshots), parsed here.
Observed behavior this adapter relies on:
- Navigation/click results contain "- Page URL:", "- Page Title:" and, for HTTP errors only,
  "- HTTP status: <code> <reason>"; an HTTP 404 is NOT a tool error.
- DNS/network failures and unmatched selectors return isError=True with "### Error".
- browser_evaluate returns "### Result" followed by the JSON-encoded return value.
- browser_snapshot returns the accessibility tree inside a ```yaml block.
- browser_take_screenshot returns an image content item (base64 PNG).
"""

import asyncio
import base64
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client  # exported via its __all__
from mcp.types import CallToolResult, ImageContent, TextContent

logger = logging.getLogger(__name__)

CONTRACT_VERSION = "playwright-mcp v0.0.86"


class PlaywrightError(Exception):
    """A tool call failed (navigation error, missing element, timeout)."""


class PlaywrightUnavailable(Exception):
    """The Playwright MCP server cannot be reached."""


@dataclass(frozen=True)
class PageInfo:
    url: str | None
    title: str | None
    http_status: int | None  # only present in results when the page answered an HTTP error


_PAGE_URL = re.compile(r"^- Page URL: (.+)$", re.MULTILINE)
_PAGE_TITLE = re.compile(r"^- Page Title: (.*)$", re.MULTILINE)
_HTTP_STATUS = re.compile(r"^- HTTP status: (\d{3})", re.MULTILINE)
_YAML_BLOCK = re.compile(r"```yaml\n(.*?)```", re.DOTALL)
_RESULT = re.compile(r"### Result\n(.*?)(?:\n### |\Z)", re.DOTALL)


def parse_page_info(text: str) -> PageInfo:
    url, title, status = _PAGE_URL.search(text), _PAGE_TITLE.search(text), _HTTP_STATUS.search(text)
    return PageInfo(
        url=url.group(1).strip() if url else None,
        title=title.group(1).strip() if title else None,
        http_status=int(status.group(1)) if status else None,
    )


def parse_snapshot(text: str) -> str:
    match = _YAML_BLOCK.search(text)
    if match is None:
        raise PlaywrightError("snapshot result has no yaml block")
    return match.group(1)


def parse_evaluate_result(text: str) -> Any:
    match = _RESULT.search(text)
    if match is None:
        raise PlaywrightError("evaluate result has no '### Result' section")
    try:
        return json.loads(match.group(1).strip())
    except json.JSONDecodeError as exc:
        raise PlaywrightError(f"evaluate result is not JSON: {exc}") from exc


def _text(result: CallToolResult) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


class PlaywrightSession:
    """One browser session (isolated context) for one investigation."""

    def __init__(self, session: ClientSession, call_timeout_seconds: float) -> None:
        self._session = session
        self._timeout = call_timeout_seconds

    async def _call(self, tool: str, arguments: dict[str, Any]) -> CallToolResult:
        started = time.monotonic()
        try:
            async with asyncio.timeout(self._timeout):
                result = await self._session.call_tool(tool, arguments)
        except TimeoutError as exc:
            raise PlaywrightError(f"{tool} timed out after {self._timeout}s") from exc
        logger.info(
            "MCP %s ok=%s %.0fms", tool, not result.is_error, (time.monotonic() - started) * 1000
        )
        if result.is_error:
            raise PlaywrightError(f"{tool}: {_text(result)[:500]}")
        return result

    async def navigate(self, url: str) -> PageInfo:
        return parse_page_info(_text(await self._call("browser_navigate", {"url": url})))

    async def click(self, target: str, element: str) -> PageInfo:
        result = await self._call("browser_click", {"target": target, "element": element})
        return parse_page_info(_text(result))

    async def press_key(self, key: str) -> None:
        await self._call("browser_press_key", {"key": key})

    async def snapshot(self) -> str:
        return parse_snapshot(_text(await self._call("browser_snapshot", {})))

    async def evaluate(self, function: str) -> Any:
        return parse_evaluate_result(
            _text(await self._call("browser_evaluate", {"function": function}))
        )

    async def screenshot(self) -> bytes:
        result = await self._call("browser_take_screenshot", {"scale": "css", "type": "png"})
        for content in result.content:
            if isinstance(content, ImageContent):
                return base64.b64decode(content.data)
        raise PlaywrightError("screenshot result has no image content")


def _unwrap(exc: BaseException) -> BaseException:
    """The MCP SDK's anyio task groups wrap errors raised inside the session."""
    while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
        exc = exc.exceptions[0]
    return exc


@asynccontextmanager
async def open_session(url: str, call_timeout_seconds: float) -> AsyncIterator[PlaywrightSession]:
    """Errors before the session is ready -> PlaywrightUnavailable; errors from the caller's
    block are re-raised unwrapped (e.g. PlaywrightError)."""
    ready = False
    try:
        async with (
            create_mcp_http_client() as http,
            streamable_http_client(url, http_client=http) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            ready = True
            browser = PlaywrightSession(session, call_timeout_seconds)
            try:
                yield browser
            finally:
                try:
                    await browser._call("browser_close", {})
                except Exception:
                    logger.warning("browser_close failed", exc_info=True)
    except BaseException as raw:
        exc = _unwrap(raw)
        if not ready and isinstance(exc, Exception):
            raise PlaywrightUnavailable(f"Playwright MCP unreachable: {exc!r}") from exc
        if exc is raw:
            raise
        raise exc from None
