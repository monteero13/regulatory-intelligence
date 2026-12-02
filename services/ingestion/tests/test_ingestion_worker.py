import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from pydantic import SecretStr

from contracts import ChangeNormalizedV1, EventEnvelope
from ingestion.accounts import PageCrawlAccount
from ingestion.normalize import DetectedChange
from ingestion.pagecrawl import PageCrawlClient
from ingestion.worker import PollingWorker

PAGES = [{"id": 1, "url": "https://a.example.gov/x"}, {"id": 2, "url": "https://b.example.gov/y"}]


def _check(check_id: int, status: str = "notified") -> dict[str, object]:
    return {"id": check_id, "status": status, "created_at": "2026-12-02T10:00:00Z"}


HISTORY = {
    1: {
        "id": 1,
        "url": "https://a.example.gov/x",
        "checks": [_check(12), _check(11), _check(10, "initial")],
    },
    2: {"id": 2, "url": "https://b.example.gov/y", "checks": [_check(20)]},
}


class FakeAccounts:
    def __init__(self, *ids: str) -> None:
        self.accounts = [PageCrawlAccount(account_id=i, token=SecretStr(f"tok-{i}")) for i in ids]

    async def list_enabled(self) -> list[PageCrawlAccount]:
        return self.accounts


class FakeChanges:
    def __init__(self) -> None:
        self.saved: list[tuple[DetectedChange, EventEnvelope[ChangeNormalizedV1]]] = []

    async def exists(self, change_id: UUID) -> bool:
        return any(c.change_id == change_id for c, _ in self.saved)

    async def save_with_event(
        self, change: DetectedChange, event: EventEnvelope[ChangeNormalizedV1]
    ) -> bool:
        if await self.exists(change.change_id):
            return False
        self.saved.append((change, event))
        return True


def _handler(failing_tokens: frozenset[str], failing_pages: frozenset[int]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if token in failing_tokens:
            return httpx.Response(401, json={"message": "Unauthenticated."})
        path = request.url.path
        if path == "/api/pages":
            return httpx.Response(200, json=PAGES)
        page_id = int(path.split("/")[3])
        if page_id in failing_pages:
            return httpx.Response(404, json={"message": "Monitor not found."})
        if path.endswith("/history"):
            return httpx.Response(200, json=HISTORY[page_id])
        return httpx.Response(200, text=f"patch {path}")

    return httpx.MockTransport(handle)


def _worker(
    accounts: FakeAccounts,
    changes: FakeChanges,
    failing_tokens: frozenset[str] = frozenset(),
    failing_pages: frozenset[int] = frozenset(),
) -> PollingWorker:
    http = httpx.AsyncClient(
        base_url="https://pagecrawl.test", transport=_handler(failing_tokens, failing_pages)
    )

    async def no_sleep(_: float) -> None:
        return None

    return PollingWorker(
        accounts,
        changes,
        lambda account: PageCrawlClient(http, account.token, max_retries=0, sleep=no_sleep),
        history_take=20,
        max_diff_chars=1_000,
    )


def test_stores_new_changes_oldest_first_and_skips_baseline() -> None:
    changes = FakeChanges()
    stored = asyncio.run(_worker(FakeAccounts("ana"), changes).poll_once())
    assert stored == 3
    assert [c.pagecrawl_check_id for c, _ in changes.saved] == [11, 12, 20]
    assert changes.saved[0][0].diff == "patch /api/pages/1/checks/11/diff.patch"
    assert changes.saved[0][0].detected_at == datetime(2026, 12, 2, 10, tzinfo=UTC)


def test_second_poll_is_idempotent() -> None:
    changes = FakeChanges()
    worker = _worker(FakeAccounts("ana"), changes)
    asyncio.run(worker.poll_once())
    assert asyncio.run(worker.poll_once()) == 0
    assert len(changes.saved) == 3


def test_same_check_in_two_accounts_is_two_changes() -> None:
    changes = FakeChanges()
    asyncio.run(_worker(FakeAccounts("ana", "luis"), changes).poll_once())
    assert {c.account_id for c, _ in changes.saved} == {"ana", "luis"}
    assert len(changes.saved) == 6


def test_failing_account_does_not_stop_others() -> None:
    changes = FakeChanges()
    stored = asyncio.run(
        _worker(
            FakeAccounts("ana", "luis"), changes, failing_tokens=frozenset({"tok-ana"})
        ).poll_once()
    )
    assert stored == 3
    assert {c.account_id for c, _ in changes.saved} == {"luis"}


def test_failing_page_does_not_stop_other_pages() -> None:
    changes = FakeChanges()
    stored = asyncio.run(
        _worker(FakeAccounts("ana"), changes, failing_pages=frozenset({1})).poll_once()
    )
    assert stored == 1
    assert changes.saved[0][0].pagecrawl_page_id == 2


def test_stored_changes_and_failures_are_counted() -> None:
    from prometheus_client import REGISTRY

    def value(name: str, **labels: str) -> float:
        return REGISTRY.get_sample_value(name, labels) or 0.0

    stored_before = value("ri_ingestion_changes_stored_total", account="metrics-acc")
    failures_before = value("ri_ingestion_poll_failures_total", scope="account")
    requests_before = value(
        "ri_ingestion_pagecrawl_requests_total", operation="list_pages", status="200"
    )
    asyncio.run(
        _worker(
            FakeAccounts("metrics-acc", "broken"),
            FakeChanges(),
            failing_tokens=frozenset({"tok-broken"}),
        ).poll_once()
    )
    assert value("ri_ingestion_changes_stored_total", account="metrics-acc") == stored_before + 3
    assert value("ri_ingestion_poll_failures_total", scope="account") == failures_before + 1
    assert (
        value("ri_ingestion_pagecrawl_requests_total", operation="list_pages", status="200")
        == requests_before + 1
    )


def test_changes_are_stored_with_pagecrawl_details(tmp_path: Any) -> None:
    from common.storage import ArtifactStore

    changes = FakeChanges()
    worker = _worker(FakeAccounts("ana"), changes)
    worker._store = ArtifactStore(tmp_path)
    asyncio.run(worker.poll_once())
    details = changes.saved[0][0].pagecrawl_details
    assert details is not None
    assert details["previous_check_id"] == 10  # check 11's previous check in history
    assert "images" in details and "elements" in details
