import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import aio_pika
import httpx
from fastapi import FastAPI
from pymongo import AsyncMongoClient

from common.app import create_app
from common.checks import mongo_check, rabbitmq_check
from common.storage import ArtifactStore
from ingestion.accounts import AccountStore, PageCrawlAccount
from ingestion.pagecrawl import PageCrawlClient
from ingestion.publisher import OutboxRelay, declare_exchange
from ingestion.repository import ChangeRepository
from ingestion.settings import IngestionSettings
from ingestion.worker import PollingWorker

logger = logging.getLogger(__name__)


def build_app(settings: IngestionSettings | None = None) -> FastAPI:
    settings = settings or IngestionSettings()  # values come from env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        mongo: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
            settings.mongodb_uri.get_secret_value()
        )
        amqp = await aio_pika.connect_robust(settings.rabbitmq_url.get_secret_value())
        http = httpx.AsyncClient(
            base_url=str(settings.pagecrawl_base_url), timeout=settings.pagecrawl_timeout_seconds
        )
        try:
            db = mongo[settings.mongodb_database]
            repository = ChangeRepository(mongo, settings.mongodb_database)
            await repository.ensure_indexes()
            channel = await amqp.channel(publisher_confirms=True, on_return_raises=True)
            relay = OutboxRelay(db, await declare_exchange(channel), settings.outbox_batch_size)

            def client_for(account: PageCrawlAccount) -> PageCrawlClient:
                return PageCrawlClient(
                    http,
                    account.token,
                    workspace_id=account.workspace_id,
                    max_retries=settings.pagecrawl_max_retries,
                    max_retry_after_seconds=settings.pagecrawl_max_retry_after_seconds,
                )

            worker = PollingWorker(
                AccountStore(db, settings.pagecrawl_token_encryption_key),
                repository,
                client_for,
                history_take=settings.pagecrawl_history_take,
                max_diff_chars=settings.max_diff_chars,
                store=ArtifactStore(settings.artifacts_dir) if settings.artifacts_dir else None,
            )
            tasks = [
                asyncio.create_task(worker.run(settings.poll_interval_seconds), name="polling"),
                asyncio.create_task(relay.run(settings.outbox_interval_seconds), name="outbox"),
            ]
            yield
            # Graceful shutdown: cancel loops; an interrupted transaction is aborted and the
            # change is picked up again on the next start (idempotent change_id).
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await http.aclose()
            await amqp.close()
            await mongo.close()

    return create_app(
        settings,
        {
            "mongodb": mongo_check(settings.mongodb_uri),
            "rabbitmq": rabbitmq_check(settings.rabbitmq_url),
        },
        lifespan=lifespan,
    )
