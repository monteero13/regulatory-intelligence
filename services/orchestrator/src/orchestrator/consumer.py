"""`change.normalized` consumer (ADR 0004/0008).

Unreadable messages go straight to the DLQ. Technical failures are retried a bounded number of
times by the consumer itself: RabbitMQ 4 quorum queues do not count `nack(requeue=True)` towards
`x-delivery-limit` (verified on 4.4), so the attempt count travels in a message header. The
delivery limit still covers consumers that die without acknowledging.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any, Protocol

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue
from pydantic import ValidationError

from common.log import trace_context
from contracts import CHANGE_NORMALIZED, ChangeNormalizedV1, EventEnvelope
from orchestrator.metrics import WORKFLOW_RUNS, WORKFLOW_SECONDS
from orchestrator.runner import WorkflowRunner

EXCHANGE = "ri.events"
DEAD_LETTER_EXCHANGE = "ri.events.dlx"
QUEUE = f"orchestrator.{CHANGE_NORMALIZED}"
DEAD_LETTER_QUEUE = f"{QUEUE}.dlq"
RETRY_HEADER = "x-ri-retry-count"

logger = logging.getLogger(__name__)


async def declare_topology(
    channel: AbstractChannel,
    delivery_limit: int,
    *,
    exchange_name: str = EXCHANGE,
    dead_letter_exchange: str = DEAD_LETTER_EXCHANGE,
    queue_name: str = QUEUE,
) -> AbstractQueue:
    """Names are overridable so integration tests run on isolated topology."""
    exchange = await channel.declare_exchange(
        exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
    )
    dlx = await channel.declare_exchange(
        dead_letter_exchange, aio_pika.ExchangeType.TOPIC, durable=True
    )
    dlq = await channel.declare_queue(
        f"{queue_name}.dlq", durable=True, arguments={"x-queue-type": "quorum"}
    )
    # Dead letters keyed by queue name: retried messages were republished to the queue directly.
    await dlq.bind(dlx, routing_key=queue_name)
    queue = await channel.declare_queue(
        queue_name,
        durable=True,
        arguments={
            "x-queue-type": "quorum",
            "x-delivery-limit": delivery_limit,
            "x-dead-letter-exchange": dead_letter_exchange,
            "x-dead-letter-routing-key": queue_name,
        },
    )
    await queue.bind(exchange, routing_key=CHANGE_NORMALIZED)
    return queue


class ExecutionHistory(Protocol):
    """Records one processing attempt of one event (ADR 0011)."""

    async def record_attempt(self, attempt: dict[str, Any]) -> None: ...


class ChangeConsumer:
    def __init__(
        self,
        runner: WorkflowRunner,
        channel: AbstractChannel,
        *,
        queue_name: str = QUEUE,
        max_attempts: int,
        retry_delay_seconds: float,
        history: ExecutionHistory | None = None,
    ) -> None:
        self._runner = runner
        self._history = history
        self._channel = channel
        self._queue_name = queue_name
        self._max_attempts = max_attempts
        self._retry_delay = retry_delay_seconds

    async def handle(self, message: AbstractIncomingMessage) -> None:
        try:
            event = EventEnvelope[ChangeNormalizedV1].model_validate_json(message.body)
        except ValidationError:
            WORKFLOW_RUNS.labels("UNREADABLE").inc()
            logger.exception("Unreadable %s message %s: dead-lettered", QUEUE, message.message_id)
            await message.reject(requeue=False)
            return

        with trace_context(correlation_id=event.correlation_id, account_id=event.account_id):
            previous = (message.headers or {}).get(RETRY_HEADER)
            attempt: dict[str, Any] = dict(
                event_id=str(event.event_id),
                change_id=str(event.payload.change_id),
                account_id=event.account_id,
                correlation_id=event.correlation_id,
                retry_count=previous if isinstance(previous, int) else 0,
                started_at=datetime.now(UTC),
            )
            started = time.monotonic()
            try:
                outcome = await self._runner.run(
                    str(event.payload.change_id), event.account_id, event.correlation_id
                )
            except Exception as exc:
                logger.exception("Workflow failed for event %s", event.event_id)
                attempt.update(outcome="FAILED", error=f"{type(exc).__name__}: {exc}"[:500])
                await self._record(attempt, started)
                await self._retry_or_dead_letter(message)
                return
            attempt.update(outcome=str(outcome), error=None)
            await self._record(attempt, started)
            logger.info("Event %s processed: %s", event.event_id, outcome)
            await message.ack()

    async def _record(self, attempt: dict[str, Any], started: float) -> None:
        elapsed = time.monotonic() - started
        WORKFLOW_RUNS.labels(str(attempt["outcome"])).inc()
        WORKFLOW_SECONDS.observe(elapsed)
        if self._history is None:
            return
        attempt["duration_ms"] = round(elapsed * 1000)
        try:
            await self._history.record_attempt(attempt)
        except Exception:
            # Diagnostics only: never changes how the message is handled.
            logger.exception("Could not record execution attempt")

    async def _retry_or_dead_letter(self, message: AbstractIncomingMessage) -> None:
        previous = (message.headers or {}).get(RETRY_HEADER)
        attempt = (previous if isinstance(previous, int) else 0) + 1
        if attempt >= self._max_attempts:
            logger.error("Giving up after %d attempts: dead-lettered", attempt)
            await message.reject(requeue=False)
            return
        # The checkpoint lets the next attempt resume instead of starting over.
        await asyncio.sleep(self._retry_delay * attempt)
        retry = aio_pika.Message(
            body=message.body,
            headers={**(message.headers or {}), RETRY_HEADER: attempt},
            content_type=message.content_type,
            message_id=message.message_id,
            correlation_id=message.correlation_id,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        # Publish the retry before acking the original: a crash in between duplicates the
        # message (harmless, the runner is idempotent) instead of losing it.
        await self._channel.default_exchange.publish(retry, routing_key=self._queue_name)
        await message.ack()
