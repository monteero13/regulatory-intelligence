"""Orchestrator against real PostgreSQL, MongoDB and RabbitMQ.

Run: uv run --env-file .env pytest -m integration tests/integration -v
"""

import asyncio
import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import aio_pika
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from orchestrator_fakes import (
    FakeAssessments,
    FakeChanges,
    FakeClassifier,
    FakeKnowledge,
    change,
    classification,
    nodes,
)
from pymongo import AsyncMongoClient

from contracts import ChangeNormalizedV1, ClassificationStatus, EventEnvelope
from ingestion.normalize import normalize, to_event
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlPage
from ingestion.repository import ChangeRepository
from orchestrator.consumer import ChangeConsumer, declare_topology
from orchestrator.domain import ChangeInput, ClassificationResult, RegulatoryContext
from orchestrator.graph import build_graph
from orchestrator.repository import MongoAssessmentStore, MongoChangeReader
from orchestrator.runner import RunOutcome, WorkflowRunner
from orchestrator.state import execution_id_for

pytestmark = pytest.mark.integration


def _postgres_dsn() -> str:
    return (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@localhost:{os.environ.get('POSTGRES_HOST_PORT', '5432')}/{os.environ['POSTGRES_DB']}"
    )


def _amqp_url() -> str:
    return f"amqp://{os.environ['RABBITMQ_USER']}:{os.environ['RABBITMQ_PASSWORD']}@localhost:5672/"


class UnreachableForUnknown(FakeChanges):
    """Known changes load; any other id behaves like a database outage (transient)."""

    async def load(self, change_id: str) -> ChangeInput | None:
        if change_id not in self.by_id:
            raise ConnectionError("simulated MongoDB outage")
        return self.by_id[change_id]


class FlakyClassifier:
    """Crashes until `healthy` is set: simulates a worker dying mid-workflow."""

    def __init__(self) -> None:
        self.healthy = False

    async def classify(
        self, change: ChangeInput, context: RegulatoryContext
    ) -> ClassificationResult:
        if not self.healthy:
            raise LookupError("simulated crash")  # non-transient: no in-graph retry
        return classification(ClassificationStatus.RELEVANT)


def test_interrupted_workflow_resumes_from_postgres_checkpoint() -> None:
    change_id = f"chg-{uuid4()}"
    knowledge, classifier, store = FakeKnowledge(), FlakyClassifier(), FakeAssessments()
    workflow_nodes = nodes(
        changes=FakeChanges(change(change_id=change_id)),
        knowledge=knowledge,
        classifier=classifier,  # type: ignore[arg-type]
        assessments=store,
    )

    async def scenario() -> None:
        async with AsyncPostgresSaver.from_conn_string(_postgres_dsn()) as saver:
            await saver.setup()
            graph = build_graph(workflow_nodes, saver, node_timeout_seconds=10, max_attempts=2)
            runner = WorkflowRunner(graph)

            with pytest.raises(LookupError):
                await runner.run(change_id, "ana", "corr")
            assert store.saved == {}

            classifier.healthy = True
            assert await runner.run(change_id, "ana", "corr") == RunOutcome.RESUMED
            assert await runner.run(change_id, "ana", "corr") == RunOutcome.DUPLICATE
            await saver.adelete_thread(execution_id_for(change_id))

    asyncio.run(scenario())
    # Nodes before the crash were not re-executed after resuming.
    assert knowledge.calls == 1
    assert store.saved[execution_id_for(change_id)]["final_result"]["status"] == "RELEVANT"


def test_orchestrator_reads_changes_written_by_ingestion() -> None:
    async def scenario() -> None:
        client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
            "mongodb://localhost:27017/?directConnection=true"
        )
        db_name = f"ri_test_{uuid4().hex[:8]}"
        try:
            page = PageCrawlPage(id=1, url="https://www.example.gov/energy")
            check = PageCrawlCheck(id=2, status="notified", created_at=datetime.now(UTC))
            detected = normalize("ana", page, check, "-5\n+3", max_diff_chars=1_000)
            await ChangeRepository(client, db_name).save_with_event(detected, to_event(detected))

            loaded = await MongoChangeReader(client[db_name]).load(str(detected.change_id))
            assert loaded is not None
            assert loaded.diff == "-5\n+3"
            assert str(loaded.source_url) == "https://www.example.gov/energy"
            assert await MongoChangeReader(client[db_name]).load("missing") is None

            store = MongoAssessmentStore(client[db_name])
            await store.save({"_id": "exec-1", "v": 1})
            await store.save({"_id": "exec-1", "v": 2})
            docs = await client[db_name]["assessments"].find({}).to_list()
            assert docs == [{"_id": "exec-1", "v": 2}]
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(scenario())


def _event(change_id: str) -> bytes:
    event = EventEnvelope[ChangeNormalizedV1](
        event_type="change.normalized",
        event_version=1,
        execution_id=str(uuid4()),
        correlation_id=change_id,
        account_id="ana",
        payload=ChangeNormalizedV1(
            change_id=uuid4() if change_id == "random" else change_id,
            source_url="https://www.example.gov/x",
            detected_at=datetime.now(UTC),
            pagecrawl_page_id=1,
            pagecrawl_check_id=2,
            pagecrawl_status="notified",
        ),
    )
    return event.model_dump_json().encode()


async def _wait_until(condition: Callable[[], bool], limit_seconds: float = 10) -> None:
    async with asyncio.timeout(limit_seconds):
        while not condition():  # noqa: ASYNC110 — polling a test double
            await asyncio.sleep(0.1)


def test_consumer_processes_deduplicates_and_dead_letters() -> None:
    suffix = uuid4().hex[:8]
    names = {
        "exchange_name": f"test.events.{suffix}",
        "dead_letter_exchange": f"test.events.dlx.{suffix}",
        "queue_name": f"test.orchestrator.{suffix}",
    }
    change_id = str(uuid4())
    store, classifier = (
        FakeAssessments(),
        FakeClassifier(classification(ClassificationStatus.NOT_RELEVANT)),
    )
    graph = build_graph(
        nodes(
            changes=UnreachableForUnknown(change(change_id=change_id)),
            classifier=classifier,
            assessments=store,
        ),
        InMemorySaver(),
        node_timeout_seconds=10,
        max_attempts=2,
    )

    async def scenario() -> None:
        connection = await aio_pika.connect(_amqp_url())
        try:
            channel = await connection.channel()
            queue = await declare_topology(channel, delivery_limit=2, **names)
            exchange = await channel.get_exchange(names["exchange_name"])
            dlq = await channel.get_queue(f"{names['queue_name']}.dlq")
            consumer = ChangeConsumer(
                WorkflowRunner(graph),
                channel,
                queue_name=names["queue_name"],
                max_attempts=3,
                retry_delay_seconds=0.1,
            )
            await queue.consume(consumer.handle)

            async def publish(body: bytes) -> None:
                await exchange.publish(aio_pika.Message(body), routing_key="change.normalized")

            # Valid event, then a duplicate delivery of the same change.
            await publish(_event(change_id))
            await publish(_event(change_id))
            await _wait_until(lambda: len(store.saved) == 1)
            await asyncio.sleep(0.5)
            assert classifier.calls == 1

            # Unreadable message: straight to the DLQ, never retried.
            await publish(b"not json")
            # Persistent technical failure (outage): retried in-graph, requeued until the
            # delivery limit, then dead-lettered.
            await publish(_event("random"))

            dead: list[bytes] = []

            async def collect() -> None:
                while len(dead) < 2:
                    message = await dlq.get(fail=False)
                    if message is None:
                        await asyncio.sleep(0.2)
                        continue
                    dead.append(message.body)
                    await message.ack()

            async with asyncio.timeout(20):
                await collect()
            assert b"not json" in dead
        finally:
            await channel.queue_delete(names["queue_name"])
            await channel.queue_delete(f"{names['queue_name']}.dlq")
            await channel.exchange_delete(names["exchange_name"])
            await channel.exchange_delete(names["dead_letter_exchange"])
            await connection.close()

    asyncio.run(scenario())
    assert store.saved[execution_id_for(change_id)]["final_result"]["status"] == "NOT_RELEVANT"
