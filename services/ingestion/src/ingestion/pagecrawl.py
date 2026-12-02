"""PageCrawl REST client. Contract: https://pagecrawl.io/api/openapi.yaml (see ADR 0006).

Models declare only the documented fields used here and ignore the rest, so additive API
changes do not break ingestion.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

from ingestion.metrics import PAGECRAWL_REQUESTS, PAGECRAWL_SECONDS

logger = logging.getLogger(__name__)

NON_RETRYABLE = {400, 401, 403, 404, 405, 422}


class PageCrawlError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class _External(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class PageCrawlCheck(_External):
    id: int
    status: str
    created_at: datetime
    ai_summary: str | None = None
    priority_score: str | None = None

    @field_validator("created_at")
    @classmethod
    def _as_utc(cls, value: datetime) -> datetime:
        # The spec documents API timestamps as UTC; a missing offset is read as UTC.
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class PageCrawlPage(_External):
    id: int
    name: str | None = None
    url: str
    status: str | None = None


class PageCrawlHistory(PageCrawlPage):
    checks: list[PageCrawlCheck] = []


class PageCrawlClient:
    """One client per PageCrawl account (token). `http` is shared and owns the base URL."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        token: SecretStr,
        *,
        workspace_id: int | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        max_retry_after_seconds: float = 120.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = http
        self._token = token
        self._workspace_id = workspace_id
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._max_retry_after = max_retry_after_seconds
        self._sleep = sleep

    async def list_pages(self) -> list[PageCrawlPage]:
        response = await self._get("list_pages", "/api/pages", {"folder": "*"})
        return [PageCrawlPage.model_validate(item) for item in response.json()]

    async def get_history(self, page_id: int, take: int) -> PageCrawlHistory:
        response = await self._get(
            "history", f"/api/pages/{page_id}/history", {"simple": 1, "take": take}
        )
        return PageCrawlHistory.model_validate(response.json())

    async def get_diff_patch(self, page_id: int, check_id: int) -> str | None:
        """Plain-text patch against the previous check, or None when PageCrawl has none (404)."""
        try:
            response = await self._get(
                "diff", f"/api/pages/{page_id}/checks/{check_id}/diff.patch", {}
            )
        except PageCrawlError as exc:
            if exc.status_code == 404:
                return None
            raise
        return response.text

    async def _get(self, operation: str, path: str, params: dict[str, Any]) -> httpx.Response:
        if self._workspace_id is not None:
            params = params | {"workspace_id": self._workspace_id}
        headers = {
            "Authorization": f"Bearer {self._token.get_secret_value()}",
            "Accept": "application/json",
        }
        for attempt in range(self._max_retries + 1):
            started = time.monotonic()
            try:
                response = await self._http.get(path, params=params, headers=headers)
            except httpx.TransportError as exc:
                PAGECRAWL_REQUESTS.labels(operation, "transport_error").inc()
                if attempt == self._max_retries:
                    raise PageCrawlError(f"GET {path} failed: {exc!r}") from exc
                await self._sleep(self._backoff * 2**attempt)
                continue
            PAGECRAWL_SECONDS.labels(operation).observe(time.monotonic() - started)
            PAGECRAWL_REQUESTS.labels(operation, str(response.status_code)).inc()

            if response.is_success:
                return response
            if response.status_code in NON_RETRYABLE or attempt == self._max_retries:
                raise PageCrawlError(
                    f"GET {path} -> HTTP {response.status_code}: {_message(response)}",
                    response.status_code,
                )
            delay = self._retry_delay(response, attempt)
            logger.warning(
                "PageCrawl HTTP %s on %s, retrying in %.1fs", response.status_code, path, delay
            )
            await self._sleep(delay)
        raise AssertionError("unreachable")

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                return min(float(retry_after), self._max_retry_after)
        return float(self._backoff * 2**attempt)


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    return str(body.get("message", ""))[:200] if isinstance(body, dict) else ""
