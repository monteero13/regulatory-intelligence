"""Outbox relay: publishes pending outbox events to RabbitMQ (ADR 0004/0006).

At-least-once: an event is marked published only after the broker confirms it. A crash between
confirm and mark republishes it; consumers deduplicate by event_id.
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any, Protocol

import aio_pika
from pymongo.asynchronous.database import AsyncDatabase

from common.log import trace_context
from ingestion.metrics import EVENTS_PUBLISHED, OUTBOX_PENDING
from ingestion.repository import OUTBOX

EXCHANGE = "ri.events"
PUBLISH_TIMEOUT_SECONDS = 10.0

logger = logging.getLogger(__name__)


class Exchange(Protocol):
    async def publish(
        self,
        message: aio_pika.Message,
        routing_key: str,
        *,
        timeout: float | None = None,  # noqa: ASYNC109 — mirrors aio-pika's signature
    ) -> Any: ...


class OutboxRelay:
    def __init__(
        self, db: AsyncDatabase[dict[str, Any]], exchange: Exchange, batch_size: int
    ) -> None:
        self._outbox = db[OUTBOX]
        self._exchange = exchange
        self._batch_size = batch_size

    async def publish_pending(self) -> int:
        """Publish up to one batch in creation order. Stops at the first failure to keep order."""
        published = 0
        cursor = (
            self._outbox.find({"published_at": None}).sort("created_at", 1).limit(self._batch_size)
        )
        async for doc in cursor:
            with trace_context(correlation_id=doc["correlation_id"]):
                message = aio_pika.Message(
                    body=doc["body"].encode(),
                    content_type="application/json",
                    message_id=doc["_id"],
                    correlation_id=doc["correlation_id"],
                    type=doc["event_type"],
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                )
                # The channel must use on_return_raises=True: an unroutable event (no bound
                # queue yet) raises here and stays pending instead of being silently dropped.
                await self._exchange.publish(
                    message, routing_key=doc["event_type"], timeout=PUBLISH_TIMEOUT_SECONDS
                )
                await self._outbox.update_one(
                    {"_id": doc["_id"]}, {"$set": {"published_at": datetime.now(UTC)}}
                )
                EVENTS_PUBLISHED.labels(doc["event_type"]).inc()
                logger.info("Published %s %s", doc["event_type"], doc["_id"])
            published += 1
        return published

    async def run(self, interval_seconds: float) -> None:
        while True:
            try:
                await self.publish_pending()
                OUTBOX_PENDING.set(await self._outbox.count_documents({"published_at": None}))
            except Exception:
                # Kept in the outbox and retried next tick; failure is logged, not hidden.
                logger.exception("Outbox publication failed")
            await asyncio.sleep(interval_seconds)


async def declare_exchange(channel: aio_pika.abc.AbstractChannel) -> aio_pika.abc.AbstractExchange:
    return await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
