"""Documents service against the fixture site, MongoDB and real PyMuPDF.

Run: docker compose --profile test up -d --build
     uv run --env-file .env pytest -m integration tests/integration -v
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pymongo import AsyncMongoClient

from common.storage import ArtifactStore
from contracts.screening import (
    Finding,
    FindingKind,
    ScreeningRequest,
    ScreeningResponse,
    ScreeningStatus,
)
from documents.download import DocumentFetcher
from documents.extraction import Chunk
from documents.repository import DocumentRepository
from documents.screener import Verdict
from documents.service import ScreeningService

pytestmark = pytest.mark.integration

FIXTURE_DOCS = Path(__file__).parents[1] / "fixtures" / "sites" / "regulator" / "docs"
DOCUMENTS_API = "http://localhost:8004/v1/screenings"


def _request(url: str, execution_id: str = "it-exec") -> dict[str, Any]:
    return {
        "execution_id": execution_id,
        "correlation_id": "it-corr",
        "change_id": "it-change",
        "account_id": "ana",
        "document_url": url,
        "technologies": ["gas boilers"],
        "parameters": ["NOx limit"],
    }


def _post(url: str) -> ScreeningResponse:
    response = httpx.post(DOCUMENTS_API, json=_request(url), timeout=60)
    assert response.status_code == 200, response.text
    return ScreeningResponse.model_validate(response.json())


def test_service_downloads_and_extracts_fixture_pdf() -> None:
    # Works with LLM screening on (any LLM) or off: the document is always validated and stored.
    result = _post("http://fixture-site/docs/amendment-2026-14.pdf")
    assert result.document_sha256 and result.page_count == 2
    assert result.storage_ref == f"artifact://documents/{result.document_sha256}/document.pdf"
    if result.status is ScreeningStatus.FAILED:
        assert result.relevant is None and result.error == "LLM screening not configured"
    else:
        assert result.status is ScreeningStatus.SCREENED and result.method == "fast"


@pytest.mark.parametrize(
    ("url", "status", "error"),
    [
        ("http://fixture-site/docs/missing.pdf", ScreeningStatus.FAILED, "HTTP 404"),
        ("http://fixture-site/index.html", ScreeningStatus.UNSUPPORTED, "not a PDF"),
        ("http://mongodb:27017/x.pdf", ScreeningStatus.UNSUPPORTED, "blocked non-public host"),
    ],
)
def test_service_rejects_unscreenable_sources(
    url: str, status: ScreeningStatus, error: str
) -> None:
    result = _post(url)
    assert result.status is status
    assert result.relevant is None
    assert error in (result.error or "")


@asynccontextmanager
async def _database() -> AsyncIterator[tuple[AsyncMongoClient[dict[str, Any]], str]]:
    client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
        "mongodb://localhost:27017/?directConnection=true"
    )
    name = f"ri_test_{uuid4().hex[:8]}"
    try:
        yield client, name
    finally:
        await client.drop_database(name)
        await client.close()


class RecordingScreener:
    def __init__(self) -> None:
        self.calls: list[list[Chunk]] = []

    async def screen(
        self, chunks: list[Chunk], technologies: list[str], parameters: list[str]
    ) -> Verdict:
        self.calls.append(chunks)
        finding = Finding(
            kind=FindingKind.THRESHOLD,
            value="3 mg/m3",
            quote="reduced from 5 mg/m3 to 3 mg/m3",
            page=2,
        )
        return Verdict(True, "NOx limit lowered", [finding])


def test_pipeline_persists_document_links_and_reuses_screening(tmp_path: Path) -> None:
    pdf = (FIXTURE_DOCS / "amendment-2026-14.pdf").read_bytes()

    async def scenario() -> None:
        async with _database() as (client, name):
            http = httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _: httpx.Response(200, content=pdf))
            )

            async def public(host: str) -> list[str]:
                return ["93.184.216.34"]

            screener = RecordingScreener()
            service = ScreeningService(
                DocumentFetcher(http, max_bytes=1_000_000, resolver=public),
                ArtifactStore(tmp_path),
                DocumentRepository(client[name]),
                screener,
                "fake:model",
                max_pages=50,
                chunk_chars=6_000,
                max_chunks=8,
            )
            first = await service.screen(
                ScreeningRequest.model_validate(_request("https://a.example.gov/x.pdf", "e1"))
            )
            second = await service.screen(
                ScreeningRequest.model_validate(_request("https://b.example.gov/y.pdf", "e2"))
            )
            assert first.relevant is True and first.pages_screened == [1, 2]
            assert second.reused and len(screener.calls) == 1

            db = client[name]
            document = await db["documents"].find_one({"_id": first.document_sha256})
            assert document is not None
            assert set(document["urls"]) == {
                "https://a.example.gov/x.pdf",
                "https://b.example.gov/y.pdf",
            }
            assert await db["document_changes"].count_documents({}) == 2
            assert await db["screenings"].count_documents({}) == 1

    asyncio.run(scenario())
