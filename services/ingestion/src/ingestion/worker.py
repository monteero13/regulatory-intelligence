"""Polling worker: PageCrawl accounts -> new checks -> changes + outbox (ADR 0006)."""

import asyncio
import logging
from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from common.log import trace_context
from common.storage import ArtifactStore
from contracts import ChangeNormalizedV1, EventEnvelope
from ingestion.accounts import PageCrawlAccount
from ingestion.enrich import collect_details
from ingestion.metrics import CHANGES_STORED, POLL_FAILURES
from ingestion.normalize import DetectedChange, change_id_for, is_change, normalize, to_event
from ingestion.pagecrawl import PageCrawlClient, PageCrawlPage

logger = logging.getLogger(__name__)


class Accounts(Protocol):
    async def list_enabled(self) -> list[PageCrawlAccount]: ...


class Changes(Protocol):
    async def exists(self, change_id: UUID) -> bool: ...

    async def save_with_event(
        self, change: DetectedChange, event: EventEnvelope[ChangeNormalizedV1]
    ) -> bool: ...


class PollingWorker:
    def __init__(
        self,
        accounts: Accounts,
        changes: Changes,
        client_for: Callable[[PageCrawlAccount], PageCrawlClient],
        *,
        history_take: int,
        max_diff_chars: int,
        store: ArtifactStore | None = None,
    ) -> None:
        """`store`: where PageCrawl images go (ADR 0016); None -> changes without details."""
        self._accounts = accounts
        self._changes = changes
        self._client_for = client_for
        self._take = history_take
        self._max_diff_chars = max_diff_chars
        self._store = store

    async def poll_once(self) -> int:
        """Number of new changes stored. A failing account or page never stops the rest."""
        stored = 0
        for account in await self._accounts.list_enabled():
            with trace_context(account_id=account.account_id):
                try:
                    stored += await self._poll_account(account)
                except Exception:
                    POLL_FAILURES.labels("account").inc()
                    logger.exception("Polling account failed")
        return stored

    async def _poll_account(self, account: PageCrawlAccount) -> int:
        client = self._client_for(account)
        stored = 0
        for page in await client.list_pages():
            try:
                stored += await self._poll_page(account.account_id, client, page)
            except Exception:
                POLL_FAILURES.labels("page").inc()
                logger.exception("Polling page %s failed", page.id)
        return stored

    async def _poll_page(
        self, account_id: str, client: PageCrawlClient, page: PageCrawlPage
    ) -> int:
        history = await client.get_history(page.id, take=self._take)
        checks = history.checks  # newest first
        stored = 0
        for index in reversed(range(len(checks))):  # oldest first: outbox order follows PageCrawl
            check = checks[index]
            if not is_change(check):
                continue
            change_id = change_id_for(account_id, page.id, check.id)
            if await self._changes.exists(change_id):
                continue
            diff = await client.get_diff_patch(page.id, check.id)
            details = None
            if self._store is not None:
                previous = checks[index + 1] if index + 1 < len(checks) else None
                details = await collect_details(
                    client, self._store, str(change_id), history, check, previous
                )
            change = normalize(
                account_id, page, check, diff, max_diff_chars=self._max_diff_chars, details=details
            )
            with trace_context(change_id=str(change.change_id)):
                if await self._changes.save_with_event(change, to_event(change)):
                    stored += 1
                    CHANGES_STORED.labels(account_id).inc()
                    logger.info("Stored change for page %s check %s", page.id, check.id)
        return stored

    async def run(self, interval_seconds: float) -> None:
        while True:
            try:
                stored = await self.poll_once()
                logger.info("Polling cycle finished: %d new changes", stored)
            except Exception:
                POLL_FAILURES.labels("cycle").inc()
                logger.exception("Polling cycle failed")
            await asyncio.sleep(interval_seconds)
