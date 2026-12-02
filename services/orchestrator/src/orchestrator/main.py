import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

import aio_pika
import httpx
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pymongo import AsyncMongoClient

from common.app import create_app
from common.checks import mongo_check, postgres_check, rabbitmq_check
from common.llm import LLMSettings, build_chat_model
from orchestrator.classifier import RelevanceClassifier, structured
from orchestrator.clients import HttpInvestigator, HttpScreener
from orchestrator.consumer import ChangeConsumer, declare_topology
from orchestrator.graph import build_graph
from orchestrator.knowledge import StaticKnowledgeProvider
from orchestrator.nodes import WorkflowNodes
from orchestrator.ports import (
    DocumentScreener,
    Investigator,
    UnavailableInvestigator,
    UnavailableScreener,
)
from orchestrator.repository import MongoAssessmentStore, MongoChangeReader
from orchestrator.runner import WorkflowRunner
from orchestrator.settings import OrchestratorSettings

logger = logging.getLogger(__name__)


def build_app(settings: OrchestratorSettings | None = None) -> FastAPI:
    settings = settings or OrchestratorSettings()  # values come from env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            amqp = await aio_pika.connect_robust(settings.rabbitmq_url.get_secret_value())
            stack.push_async_callback(amqp.close)
            channel = await amqp.channel()
            await channel.set_qos(prefetch_count=settings.consumer_prefetch)
            queue = await declare_topology(channel, settings.delivery_limit)

            if settings.workflow_consumer_enabled:
                runner = await _build_runner(settings, stack)
                consumer = ChangeConsumer(
                    runner,
                    channel,
                    max_attempts=settings.message_max_attempts,
                    retry_delay_seconds=settings.message_retry_delay_seconds,
                )
                await queue.consume(consumer.handle)
                logger.info("Workflow consumer started")
            else:
                logger.info("Workflow consumer disabled (WORKFLOW_CONSUMER_ENABLED=false)")
            yield

    return create_app(
        settings,
        {
            "mongodb": mongo_check(settings.mongodb_uri),
            "postgres": postgres_check(settings.postgres_dsn),
            "rabbitmq": rabbitmq_check(settings.rabbitmq_url),
        },
        lifespan=lifespan,
    )


async def _build_runner(settings: OrchestratorSettings, stack: AsyncExitStack) -> WorkflowRunner:
    llm = LLMSettings()  # fails fast if LLM_* is incomplete
    mongo: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
        settings.mongodb_uri.get_secret_value()
    )
    stack.push_async_callback(mongo.close)
    db = mongo[settings.mongodb_database]

    checkpointer = await stack.enter_async_context(
        AsyncPostgresSaver.from_conn_string(settings.postgres_dsn.get_secret_value())
    )
    await checkpointer.setup()  # idempotent: creates/migrates checkpoint tables

    if settings.knowledge_static_path is None:  # guaranteed by settings validation
        raise RuntimeError("KNOWLEDGE_STATIC_PATH missing")
    nodes = WorkflowNodes(
        changes=MongoChangeReader(db),
        knowledge=StaticKnowledgeProvider(settings.knowledge_static_path),
        classifier=RelevanceClassifier(
            structured(build_chat_model(llm)),
            llm.model_identifier,
            timeout_seconds=llm.timeout_seconds,
            max_attempts=llm.max_attempts,
            max_diff_chars=llm.max_diff_chars,
        ),
        investigator=await _investigator(settings, stack),
        screener=await _screener(settings, stack),
        assessments=MongoAssessmentStore(db),
    )
    graph = build_graph(
        nodes,
        checkpointer,
        node_timeout_seconds=settings.node_timeout_seconds,
        max_attempts=settings.node_max_attempts,
    )
    return WorkflowRunner(graph)


async def _investigator(settings: OrchestratorSettings, stack: AsyncExitStack) -> Investigator:
    if settings.browser_url is None:
        logger.warning("BROWSER_URL not set: investigations will end in PENDING_REVIEW")
        return UnavailableInvestigator()
    http = httpx.AsyncClient(
        base_url=str(settings.browser_url), timeout=settings.browser_timeout_seconds
    )
    stack.push_async_callback(http.aclose)
    return HttpInvestigator(http)


async def _screener(settings: OrchestratorSettings, stack: AsyncExitStack) -> DocumentScreener:
    if settings.documents_url is None:
        logger.warning("DOCUMENTS_URL not set: document screenings will be unavailable")
        return UnavailableScreener()
    http = httpx.AsyncClient(
        base_url=str(settings.documents_url), timeout=settings.documents_timeout_seconds
    )
    stack.push_async_callback(http.aclose)
    return HttpScreener(http)
