"""PageCrawl client against responses shaped after the official OpenAPI spec."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from ingestion.pagecrawl import PageCrawlClient, PageCrawlError

PAGE = {
    "id": 1234,
    "name": "Energy regulation",
    "slug": "energy-regulation-a1b2",
    "url": "https://www.example.gov/regulations/energy",
    "status": "ok",
    "last_checked_at": "2026-12-02T10:15:00.000000Z",
    "latest": {"contents": "Article 4 ...", "changed_at": "2026-12-02 10:15:00"},
    "elements": [{"id": 5101, "label": "Main"}],
}
HISTORY = PAGE | {
    "checks": [
        {
            "id": 98765,
            "status": "notified",
            "created_at": "2026-12-02T10:15:00.000000Z",
            "ai_summary": "Threshold changed from 5 to 3 mg/m3",
            "priority_score": "72.50",
            "elements": {"5101": {"id": 1, "element_id": 5101, "contents": "x", "changed": 1}},
        },
        {"id": 98700, "status": "initial", "created_at": "2026-11-01 09:00:00", "elements": []},
    ],
    "history": [],
}

Handler = Callable[[httpx.Request], httpx.Response]


def _client(handler: Handler, sleeps: list[float] | None = None, **kwargs: int) -> PageCrawlClient:
    async def fake_sleep(seconds: float) -> None:
        (sleeps if sleeps is not None else []).append(seconds)

    http = httpx.AsyncClient(
        base_url="https://pagecrawl.test", transport=httpx.MockTransport(handler)
    )
    return PageCrawlClient(http, SecretStr("tok-123"), sleep=fake_sleep, **kwargs)


def test_list_pages_sends_auth_and_folder_param() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[PAGE])

    pages = asyncio.run(_client(handler, workspace_id=7).list_pages())
    assert [p.id for p in pages] == [1234]
    assert seen[0].headers["Authorization"] == "Bearer tok-123"
    assert seen[0].url.params["folder"] == "*"
    assert seen[0].url.params["workspace_id"] == "7"


def test_history_parses_checks_and_normalizes_naive_timestamps_to_utc() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/pages/1234/history"
        assert request.url.params["take"] == "20"
        return httpx.Response(200, json=HISTORY)

    history = asyncio.run(_client(handler).get_history(1234, take=20))
    assert [c.id for c in history.checks] == [98765, 98700]
    assert history.checks[0].ai_summary == "Threshold changed from 5 to 3 mg/m3"
    assert history.checks[1].created_at == datetime(2026, 11, 1, 9, 0, tzinfo=UTC)


def test_diff_patch_returns_text_and_none_on_404() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/98765/diff.patch"):
            return httpx.Response(200, text="@@ -1 +1 @@\n-5 mg\n+3 mg\n")
        return httpx.Response(404, json={"message": "Not Found"})

    client = _client(handler)
    assert asyncio.run(client.get_diff_patch(1234, 98765)) == "@@ -1 +1 @@\n-5 mg\n+3 mg\n"
    assert asyncio.run(client.get_diff_patch(1234, 1)) is None


def test_429_honors_retry_after() -> None:
    responses = iter(
        [
            httpx.Response(
                429, headers={"Retry-After": "7"}, json={"message": "Too Many Attempts."}
            ),
            httpx.Response(200, json=[PAGE]),
        ]
    )
    sleeps: list[float] = []
    pages = asyncio.run(_client(lambda _: next(responses), sleeps).list_pages())
    assert len(pages) == 1
    assert sleeps == [7.0]


def test_retry_after_is_capped() -> None:
    responses = iter(
        [httpx.Response(429, headers={"Retry-After": "3600"}), httpx.Response(200, json=[])]
    )
    sleeps: list[float] = []
    asyncio.run(_client(lambda _: next(responses), sleeps, max_retry_after_seconds=60).list_pages())
    assert sleeps == [60.0]


def test_5xx_retries_are_bounded() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503, text="unavailable")

    with pytest.raises(PageCrawlError) as exc:
        asyncio.run(_client(handler, max_retries=2).list_pages())
    assert exc.value.status_code == 503
    assert len(calls) == 3


def test_401_is_not_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(401, json={"message": "Unauthenticated."})

    with pytest.raises(PageCrawlError, match="Unauthenticated"):
        asyncio.run(_client(handler).list_pages())
    assert len(calls) == 1


def test_transport_errors_are_retried_then_raised() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    sleeps: list[float] = []
    with pytest.raises(PageCrawlError):
        asyncio.run(_client(handler, sleeps, max_retries=2).list_pages())
    assert sleeps == [1.0, 2.0]
