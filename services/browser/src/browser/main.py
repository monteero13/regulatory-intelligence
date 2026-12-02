import asyncio
import logging

from fastapi import FastAPI, HTTPException

from browser.investigator import Investigator
from browser.playwright import PlaywrightUnavailable, open_session
from browser.selector import LLMCandidateSelector, structured
from browser.settings import BrowserSettings
from common.app import ReadinessCheck, create_app
from common.checks import writable_dir_check
from common.log import trace_context
from common.storage import ArtifactStore
from contracts.investigation import InvestigationRequest, InvestigationResponse

logger = logging.getLogger(__name__)


def build_app(settings: BrowserSettings | None = None) -> FastAPI:
    settings = settings or BrowserSettings()  # values come from env
    mcp_url = str(settings.playwright_mcp_url)
    investigator = Investigator(
        ArtifactStore(settings.artifacts_dir),
        _selector() if settings.llm_selection_enabled else None,
        settings.max_actions_per_page,
    )
    app = create_app(
        settings,
        {
            "artifacts": writable_dir_check(settings.artifacts_dir),
            "playwright_mcp": _mcp_check(mcp_url),
        },
    )

    @app.post("/v1/investigations")
    async def investigate(request: InvestigationRequest) -> InvestigationResponse:
        with trace_context(
            execution_id=request.execution_id,
            correlation_id=request.correlation_id,
            change_id=request.change_id,
            account_id=request.account_id,
        ):
            try:
                async with asyncio.timeout(settings.investigation_timeout_seconds):
                    async with open_session(mcp_url, settings.mcp_call_timeout_seconds) as browser:
                        result = await investigator.run(browser, request)
            except PlaywrightUnavailable as exc:
                logger.exception("Playwright MCP unavailable")
                raise HTTPException(503, "browser backend unavailable") from exc
            except TimeoutError as exc:
                logger.exception("Investigation timed out")
                raise HTTPException(504, "investigation timed out") from exc
            logger.info(
                "Investigation %s: %d screenshots, %d documents, selection=%s",
                result.status,
                len(result.screenshots),
                len(result.document_refs),
                result.selection,
            )
            return result

    return app


def _selector() -> LLMCandidateSelector:
    from common.llm import LLMSettings, build_chat_model

    llm = LLMSettings()  # fails fast if LLM_* is incomplete
    return LLMCandidateSelector(structured(build_chat_model(llm)), llm.timeout_seconds)


def _mcp_check(url: str) -> ReadinessCheck:
    async def check() -> None:
        async with open_session(url, call_timeout_seconds=5):
            pass

    return check
