import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pymongo import AsyncMongoClient

from browser.investigator import Investigator
from browser.metrics import INVESTIGATION_SECONDS, INVESTIGATIONS
from browser.playwright import CONTRACT_VERSION, PlaywrightUnavailable, open_session
from browser.repository import InvestigationStore
from browser.selector import PROMPT_VERSION, LLMCandidateSelector, structured
from browser.settings import BrowserSettings
from common.app import ReadinessCheck, create_app
from common.checks import mongo_check, writable_dir_check
from common.log import trace_context
from common.storage import ArtifactStore
from contracts.investigation import InvestigationRequest, InvestigationResponse, Tooling

logger = logging.getLogger(__name__)


def build_app(settings: BrowserSettings | None = None) -> FastAPI:
    settings = settings or BrowserSettings()  # values come from env
    mcp_url = str(settings.playwright_mcp_url)
    selector = _selector(settings) if settings.llm_selection_enabled else None
    investigator = Investigator(
        ArtifactStore(settings.artifacts_dir), selector, settings.max_actions_per_page
    )
    mongo: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
        settings.mongodb_uri.get_secret_value()
    )
    store = InvestigationStore(mongo[settings.mongodb_database])

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            await store.ensure_indexes()
            yield
        finally:
            await mongo.close()

    app = create_app(
        settings,
        {
            "artifacts": writable_dir_check(settings.artifacts_dir),
            "mongodb": mongo_check(settings.mongodb_uri),
            "playwright_mcp": _mcp_check(mcp_url),
        },
        lifespan=lifespan,
    )

    @app.post("/v1/investigations")
    async def investigate(request: InvestigationRequest) -> InvestigationResponse:
        with trace_context(
            execution_id=request.execution_id,
            correlation_id=request.correlation_id,
            change_id=request.change_id,
            account_id=request.account_id,
        ):
            started = time.monotonic()
            try:
                async with asyncio.timeout(settings.investigation_timeout_seconds):
                    async with open_session(mcp_url, settings.mcp_call_timeout_seconds) as browser:
                        result = await investigator.run(browser, request)
                        server, calls = browser.server, browser.calls
            except PlaywrightUnavailable as exc:
                INVESTIGATIONS.labels("UNAVAILABLE", "none").inc()
                logger.exception("Playwright MCP unavailable")
                raise HTTPException(503, "browser backend unavailable") from exc
            except TimeoutError as exc:
                INVESTIGATIONS.labels("TIMEOUT", "none").inc()
                logger.exception("Investigation timed out")
                raise HTTPException(504, "investigation timed out") from exc

            INVESTIGATIONS.labels(result.status, result.selection).inc()
            INVESTIGATION_SECONDS.observe(time.monotonic() - started)
            used_llm = result.selection == "llm" and selector is not None
            result = result.model_copy(
                update={
                    "investigation_id": uuid4().hex,
                    "tooling": Tooling(
                        mcp_server=server,
                        adapter_contract=CONTRACT_VERSION,
                        mcp_calls=len(calls),
                        selector_model=selector.model_id if used_llm and selector else None,
                        selector_prompt_version=PROMPT_VERSION if used_llm else None,
                    ),
                }
            )
            # Not traceable -> not returned: a storage failure surfaces as HTTP 500.
            await store.save(request, result, calls)
            logger.info(
                "Investigation %s: %d screenshots, %d documents, selection=%s",
                result.status,
                len(result.screenshots),
                len(result.document_refs),
                result.selection,
            )
            return result

    return app


def _selector(settings: BrowserSettings) -> LLMCandidateSelector:
    from common.llm import LLMSettings, build_chat_model
    from common.llm_audit import mongo_recorder

    llm = LLMSettings()  # fails fast if LLM_* is incomplete
    audit = mongo_recorder(settings.mongodb_uri.get_secret_value(), settings.mongodb_database)
    model = build_chat_model(llm, service="browser", audit_recorder=audit)
    return LLMCandidateSelector(structured(model), llm.timeout_seconds, llm.model_identifier)


def _mcp_check(url: str) -> ReadinessCheck:
    async def check() -> None:
        async with open_session(url, call_timeout_seconds=5):
            pass

    return check
