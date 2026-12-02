"""Screening pipeline: download -> store -> extract -> chunk -> select -> LLM -> persist."""

import asyncio
import hashlib
import json
import logging
from typing import Any, Protocol

from common.storage import ArtifactStore
from contracts.screening import ScreeningRequest, ScreeningResponse, ScreeningStatus
from documents.agent import AGENT_PROMPT_VERSION
from documents.download import DocumentRejected, DownloadFailed
from documents.extraction import Chunk, UnsupportedPdf, chunk_pages, extract_pages, select_chunks
from documents.metrics import DOCUMENT_BYTES
from documents.screener import PROMPT_VERSION, ScreeningFailed, Verdict

logger = logging.getLogger(__name__)


class Fetcher(Protocol):
    async def fetch(self, url: str) -> bytes: ...


class Repository(Protocol):
    async def save_document(
        self, sha256: str, url: str, storage_ref: str, page_count: int, metadata: dict[str, str]
    ) -> None: ...
    async def find_screening(self, screening_id: str) -> ScreeningResponse | None: ...
    async def save_screening(self, screening_id: str, result: ScreeningResponse) -> None: ...
    async def link(
        self, request: ScreeningRequest, sha256: str, screening_id: str | None
    ) -> None: ...


class Screener(Protocol):
    async def screen(
        self, chunks: list[Chunk], technologies: list[str], parameters: list[str]
    ) -> Verdict: ...


class Agent(Protocol):
    async def screen(
        self, document_id: str, page_count: int, technologies: list[str], parameters: list[str]
    ) -> tuple[Verdict, list[int]]: ...


def screening_id_for(
    sha256: str, terms: list[str], model_id: str, prompt_version: str = PROMPT_VERSION
) -> str:
    """Same document + same knowledge terms + same prompt/model -> same screening (reused)."""
    key = json.dumps([sha256, sorted(t.casefold() for t in terms), prompt_version, model_id])
    return hashlib.sha256(key.encode()).hexdigest()


class ScreeningService:
    def __init__(
        self,
        fetcher: Fetcher,
        store: ArtifactStore,
        repository: Repository,
        screener: Screener | None,
        model_id: str | None,
        *,
        max_pages: int,
        chunk_chars: int,
        max_chunks: int,
        agent: Agent | None = None,
    ) -> None:
        self._fetcher = fetcher
        self._store = store
        self._repo = repository
        self._screener = screener
        self._model_id = model_id
        self._max_pages = max_pages
        self._chunk_chars = chunk_chars
        self._max_chunks = max_chunks
        self._agent = agent

    async def screen(self, request: ScreeningRequest) -> ScreeningResponse:
        url = str(request.document_url)

        def outcome(status: ScreeningStatus, error: str, **extra: object) -> ScreeningResponse:
            logger.warning("Screening %s for %s: %s", status, url, error)
            return ScreeningResponse.model_validate(
                {"document_url": url, "status": status, "relevant": None, "error": error} | extra
            )

        try:
            data = await self._fetcher.fetch(url)
        except DocumentRejected as exc:
            return outcome(ScreeningStatus.UNSUPPORTED, str(exc))
        except DownloadFailed as exc:
            return outcome(ScreeningStatus.FAILED, str(exc))

        DOCUMENT_BYTES.observe(len(data))
        sha256 = hashlib.sha256(data).hexdigest()
        ref = self._store.put("documents", sha256, "document.pdf", data)
        identity: dict[str, Any] = {"document_sha256": sha256, "storage_ref": ref}
        try:
            pages, metadata = await asyncio.to_thread(extract_pages, data, self._max_pages)
        except UnsupportedPdf as exc:
            await self._repo.link(request, sha256, None)
            return outcome(ScreeningStatus.UNSUPPORTED, str(exc), **identity)
        await self._repo.save_document(sha256, url, ref, len(pages), metadata)
        identity["page_count"] = len(pages)

        chunks = chunk_pages(pages, self._chunk_chars)
        if not chunks:
            await self._repo.link(request, sha256, None)
            return outcome(
                ScreeningStatus.NO_TEXT, "no extractable text (OCR is post-MVP)", **identity
            )
        if self._screener is None or self._model_id is None:
            await self._repo.link(request, sha256, None)
            return outcome(ScreeningStatus.FAILED, "LLM screening not configured", **identity)

        terms = request.technologies + request.parameters
        selected, complete = select_chunks(chunks, terms, self._max_chunks)
        matched = any(t.casefold() in c.text.casefold() for c in chunks for t in terms if t)
        # Fast path cannot decide reliably: no literal term match (e.g. another language) or
        # term-bearing chunks left out -> bounded MCP agent (ADR 0013).
        use_agent = self._agent is not None and bool(terms) and (not matched or not complete)
        prompt_version = AGENT_PROMPT_VERSION if use_agent else PROMPT_VERSION
        screening_id = screening_id_for(sha256, terms, self._model_id, prompt_version)
        cached = await self._repo.find_screening(screening_id)
        if cached is not None:
            await self._repo.link(request, sha256, screening_id)
            return cached.model_copy(update={"document_url": url, "reused": True})

        try:
            if use_agent and self._agent is not None:
                verdict, pages_seen = await self._agent.screen(
                    sha256, len(pages), request.technologies, request.parameters
                )
            else:
                verdict = await self._screener.screen(
                    selected, request.technologies, request.parameters
                )
                pages_seen = sorted({p for c in selected for p in c.pages})
        except ScreeningFailed as exc:
            await self._repo.link(request, sha256, None)
            return outcome(ScreeningStatus.FAILED, f"LLM screening failed: {exc}", **identity)

        relevant, explanation = verdict.relevant, verdict.explanation
        if relevant is False and not complete and not use_agent:
            relevant = None
            explanation += " [not all pages mentioning the department's terms were screened]"
        result = ScreeningResponse(
            document_url=url,
            status=ScreeningStatus.SCREENED,
            relevant=relevant,
            explanation=explanation,
            findings=verdict.findings,
            pages_screened=pages_seen,
            coverage_complete=complete and not use_agent,
            screening_id=screening_id,
            classifier=self._model_id,
            prompt_version=prompt_version,
            method="agent" if use_agent else "fast",
            **identity,
        )
        # Only decided verdicts are reused: an undecided one must be retried next time
        # (configuration, prompt or model may have improved).
        if result.relevant is not None:
            await self._repo.save_screening(screening_id, result)
            await self._repo.link(request, sha256, screening_id)
        else:
            await self._repo.link(request, sha256, None)
        return result
