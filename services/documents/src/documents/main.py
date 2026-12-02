import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from pymongo import AsyncMongoClient

from common.app import create_app
from common.checks import mongo_check, writable_dir_check
from common.log import trace_context
from common.storage import ArtifactStore
from contracts.screening import ScreeningRequest, ScreeningResponse
from documents.agent import PdfScreeningAgent, http_connector
from documents.download import DocumentFetcher
from documents.metrics import SCREENING_SECONDS, SCREENINGS
from documents.repository import DocumentRepository
from documents.screener import DocumentScreener, structured
from documents.service import ScreeningService
from documents.settings import DocumentsSettings

logger = logging.getLogger(__name__)


def build_app(settings: DocumentsSettings | None = None) -> FastAPI:
    settings = settings or DocumentsSettings()  # values come from env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        mongo: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
            settings.mongodb_uri.get_secret_value()
        )
        http = httpx.AsyncClient(timeout=settings.download_timeout_seconds)
        try:
            screener, model_id, agent = (
                _screener(settings) if settings.llm_screening_enabled else (None, None, None)
            )
            app.state.service = ScreeningService(
                DocumentFetcher(
                    http,
                    max_bytes=settings.max_document_bytes,
                    allowed_private_hosts=settings.allowed_private_host_set,
                    user_agent=settings.browser_user_agent,
                ),
                ArtifactStore(settings.artifacts_dir),
                DocumentRepository(mongo[settings.mongodb_database]),
                screener,
                model_id,
                max_pages=settings.max_pages,
                chunk_chars=settings.chunk_chars,
                max_chunks=settings.max_chunks,
                agent=agent,
            )
            yield
        finally:
            await http.aclose()
            await mongo.close()

    app = create_app(
        settings,
        {
            "mongodb": mongo_check(settings.mongodb_uri),
            "artifacts": writable_dir_check(settings.artifacts_dir),
        },
        lifespan=lifespan,
    )

    @app.post("/v1/screenings")
    async def screen(request: ScreeningRequest, http_request: Request) -> ScreeningResponse:
        with trace_context(
            execution_id=request.execution_id,
            correlation_id=request.correlation_id,
            change_id=request.change_id,
            account_id=request.account_id,
        ):
            service: ScreeningService = http_request.app.state.service
            started = time.monotonic()
            result = await service.screen(request)
            SCREENINGS.labels(
                result.status, str(result.relevant).lower(), str(result.reused).lower()
            ).inc()
            SCREENING_SECONDS.observe(time.monotonic() - started)
            logger.info(
                "Screening %s relevant=%s reused=%s", result.status, result.relevant, result.reused
            )
            return result

    return app


def _screener(
    settings: DocumentsSettings,
) -> tuple[DocumentScreener, str, PdfScreeningAgent | None]:
    from common.llm import LLMSettings, build_chat_model
    from common.llm_audit import mongo_recorder

    llm = LLMSettings()  # fails fast if LLM_* is incomplete
    audit = mongo_recorder(settings.mongodb_uri.get_secret_value(), settings.mongodb_database)
    model = build_chat_model(llm, service="documents", audit_recorder=audit)
    screener = DocumentScreener(
        structured(model), timeout_seconds=llm.timeout_seconds, max_attempts=llm.max_attempts
    )
    agent = (
        PdfScreeningAgent(
            model,
            http_connector(settings.pdf_mcp_url),
            max_tool_calls=settings.pdf_agent_max_tool_calls,
            timeout_seconds=settings.pdf_agent_timeout_seconds,
            max_result_chars=settings.pdf_agent_max_result_chars,
        )
        if settings.pdf_agent_enabled
        else None
    )
    return screener, llm.model_identifier, agent
