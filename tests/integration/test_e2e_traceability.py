"""End-to-end traceability: one change through every service, then read back its trace.

Real: MongoDB (ri_business), RabbitMQ (isolated topology), PostgreSQL checkpoints, browser +
Playwright MCP on the fixture site, documents service, orchestrator trace API (container).
Fake: only the LLM classifier (returns AMBIGUOUS so the investigation branch runs).

Run: docker compose --profile test up -d --build
     uv run --env-file .env pytest -m integration tests/integration/test_e2e_traceability.py -v
"""

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import aio_pika
import httpx
import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from orchestrator_fakes import FakeClassifier, classification
from pymongo import AsyncMongoClient

from contracts import ChangeNormalizedV1, ClassificationStatus, EventEnvelope
from ingestion.normalize import normalize, to_event
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlPage
from orchestrator.clients import HttpInvestigator, HttpScreener
from orchestrator.consumer import ChangeConsumer, declare_topology
from orchestrator.domain import NextAction
from orchestrator.graph import build_graph
from orchestrator.knowledge import StaticKnowledgeProvider
from orchestrator.nodes import WorkflowNodes
from orchestrator.repository import MongoAssessmentStore, MongoChangeReader, MongoExecutionHistory
from orchestrator.runner import WorkflowRunner
from orchestrator.state import execution_id_for

pytestmark = pytest.mark.integration

ROOT = Path(__file__).parents[2]
DIFF = "@@ -1 +1 @@\n-View amendment details (draft)\n+View amendment details\n"


def _postgres_dsn() -> str:
    return (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@localhost:{os.environ.get('POSTGRES_HOST_PORT', '5432')}/{os.environ['POSTGRES_DB']}"
    )


def _amqp_url() -> str:
    return f"amqp://{os.environ['RABBITMQ_USER']}:{os.environ['RABBITMQ_PASSWORD']}@localhost:5672/"


async def _store_change(db: Any) -> tuple[str, EventEnvelope[ChangeNormalizedV1]]:
    """Persist a change exactly as ingestion does; the outbox entry is marked published so
    the dev stack's relay does not also deliver it to the real orchestrator queue."""
    page = PageCrawlPage(
        id=900_000 + int(uuid4().int % 99_999), url="http://fixture-site/index.html"
    )
    check = PageCrawlCheck(
        id=int(uuid4().int % 10**9), status="notified", created_at=datetime.now(UTC)
    )
    change = normalize("e2e-account", page, check, DIFF, max_diff_chars=10_000)
    event = to_event(change)
    doc = change.model_dump(exclude={"change_id"}) | {
        "_id": str(change.change_id),
        "source_url": str(change.source_url),
    }
    await db["changes"].insert_one(doc)
    await db["outbox"].insert_one(
        {
            "_id": str(event.event_id),
            "event_type": event.event_type,
            "correlation_id": event.correlation_id,
            "body": event.model_dump_json(),
            "created_at": datetime.now(UTC),
            "published_at": datetime.now(UTC),
        }
    )
    return str(change.change_id), event


async def _cleanup(db: Any, saver: AsyncPostgresSaver, change_id: str) -> None:
    execution_id = execution_id_for(change_id)
    await db["changes"].delete_one({"_id": change_id})
    await db["outbox"].delete_many({"correlation_id": change_id})
    await db["executions"].delete_one({"_id": execution_id})
    await db["assessments"].delete_one({"_id": execution_id})
    await db["investigations"].delete_many({"change_id": change_id})
    await db["document_changes"].delete_many({"change_id": change_id})
    await saver.adelete_thread(execution_id)


def test_change_is_traceable_across_all_services() -> None:
    async def scenario() -> dict[str, Any]:
        mongo: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
            "mongodb://localhost:27017/?directConnection=true"
        )
        db = mongo["ri_business"]
        suffix = uuid4().hex[:8]
        names = {
            "exchange_name": f"e2e.events.{suffix}",
            "dead_letter_exchange": f"e2e.dlx.{suffix}",
            "queue_name": f"e2e.orchestrator.{suffix}",
        }
        async with (
            AsyncPostgresSaver.from_conn_string(_postgres_dsn()) as saver,
            httpx.AsyncClient(base_url="http://localhost:8003", timeout=180) as browser_http,
            httpx.AsyncClient(base_url="http://localhost:8004", timeout=120) as documents_http,
        ):
            await saver.setup()
            change_id, event = await _store_change(db)
            connection = await aio_pika.connect(_amqp_url())
            channel = await connection.channel()
            try:
                nodes = WorkflowNodes(
                    changes=MongoChangeReader(db),
                    knowledge=StaticKnowledgeProvider(
                        ROOT / "infrastructure" / "knowledge" / "example-context.json"
                    ),
                    classifier=FakeClassifier(
                        classification(ClassificationStatus.AMBIGUOUS, NextAction.INVESTIGATE)
                    ),
                    investigator=HttpInvestigator(browser_http),
                    screener=HttpScreener(documents_http),
                    assessments=MongoAssessmentStore(db),
                )
                graph = build_graph(nodes, saver, node_timeout_seconds=60, max_attempts=2)
                consumer = ChangeConsumer(
                    WorkflowRunner(graph),
                    channel,
                    queue_name=names["queue_name"],
                    max_attempts=2,
                    retry_delay_seconds=0.1,
                    history=MongoExecutionHistory(db),
                )
                queue = await declare_topology(channel, delivery_limit=3, **names)
                await queue.consume(consumer.handle)
                exchange = await channel.get_exchange(names["exchange_name"])
                await exchange.publish(
                    aio_pika.Message(event.model_dump_json().encode()),
                    routing_key="change.normalized",
                )
                async with asyncio.timeout(120):
                    while (  # noqa: ASYNC110 — polling MongoDB
                        await db["executions"].find_one({"_id": execution_id_for(change_id)})
                        is None
                    ):
                        await asyncio.sleep(0.5)

                async with httpx.AsyncClient(timeout=30) as http:
                    response = await http.get(f"http://localhost:8002/v1/traces/{change_id}")
                assert response.status_code == 200, response.text
                return dict(response.json())
            finally:
                await channel.queue_delete(names["queue_name"])
                await channel.queue_delete(f"{names['queue_name']}.dlq")
                await channel.exchange_delete(names["exchange_name"])
                await channel.exchange_delete(names["dead_letter_exchange"])
                await connection.close()
                await _cleanup(db, saver, change_id)
                await mongo.close()

    trace = asyncio.run(scenario())
    change_id = trace["change_id"]

    # One correlation id everywhere: the change id.
    assert trace["correlation_ids"] == [change_id]
    # Ingestion
    assert trace["change"]["pagecrawl_status"] == "notified"
    assert "diff" not in trace["change"]
    assert [e["event_type"] for e in trace["events"]] == ["change.normalized"]
    # Execution history (orchestrator consumer)
    assert trace["execution"]["attempt_count"] == 1
    assert trace["execution"]["attempts"][0]["outcome"] == "COMPLETED"
    # Assessment: ambiguous -> investigated -> reassessed with the detail view
    assessment = trace["assessment"]
    assert assessment["final_result"]["status"] in {"PENDING_REVIEW", "RELEVANT"}
    assert assessment["final_result"]["reason"] != "classification"  # went through investigation
    assert assessment["classifier"] == "fake:model"
    assert assessment["prompt_version"] == "classify_relevance/v1"
    # Browser investigation with tool versions and MCP call metadata
    [investigation] = trace["investigations"]
    tooling = investigation["response"]["tooling"]
    assert tooling["mcp_server"].startswith("Playwright")
    assert tooling["adapter_contract"] == "playwright-mcp v0.0.86"
    assert tooling["mcp_calls"] == len(investigation["mcp_calls"]) > 0
    assert investigation["response"]["screenshots"]
    # Documents: the PDF attached in the modal is collected for later processing, not screened
    # (only a change that is itself a document is screened, ADR 0018)
    pdf = "http://fixture-site/docs/amendment-2026-14.pdf"
    assert pdf in assessment["final_result"]["document_refs"]
    assert trace["documents"] == []


def test_unknown_change_trace_is_404() -> None:
    response = httpx.get(f"http://localhost:8002/v1/traces/{uuid4()}", timeout=10)
    assert response.status_code == 404
