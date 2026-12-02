import asyncio
from pathlib import Path
from typing import Any

import pytest
from documents_pdfs import make_pdf

from common.storage import ArtifactStore
from contracts.screening import (
    Finding,
    FindingKind,
    ScreeningRequest,
    ScreeningResponse,
    ScreeningStatus,
)
from documents.download import DocumentRejected, DownloadFailed
from documents.extraction import Chunk
from documents.screener import ScreeningFailed, Verdict
from documents.service import ScreeningService

RELEVANT_PDF = make_pdf(
    ["Regulation on combustion plants", "The NOx limit for gas boilers is 3 mg/m3."]
)
FINDING = Finding(kind=FindingKind.THRESHOLD, value="3 mg/m3", quote="NOx limit", page=2)


class FakeFetcher:
    def __init__(self, result: bytes | Exception) -> None:
        self.result = result

    async def fetch(self, url: str) -> bytes:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeRepo:
    def __init__(self) -> None:
        self.documents: dict[str, dict[str, Any]] = {}
        self.screenings: dict[str, ScreeningResponse] = {}
        self.links: dict[str, str | None] = {}

    async def save_document(
        self, sha256: str, url: str, storage_ref: str, page_count: int, metadata: dict[str, str]
    ) -> None:
        self.documents[sha256] = {"url": url, "pages": page_count}

    async def find_screening(self, screening_id: str) -> ScreeningResponse | None:
        return self.screenings.get(screening_id)

    async def save_screening(self, screening_id: str, result: ScreeningResponse) -> None:
        self.screenings[screening_id] = result

    async def link(self, request: ScreeningRequest, sha256: str, screening_id: str | None) -> None:
        self.links[f"{request.execution_id}:{sha256}"] = screening_id


class FakeScreener:
    def __init__(self, verdict: Verdict | Exception) -> None:
        self.verdict = verdict
        self.calls: list[list[Chunk]] = []

    async def screen(
        self, chunks: list[Chunk], technologies: list[str], parameters: list[str]
    ) -> Verdict:
        self.calls.append(chunks)
        if isinstance(self.verdict, Exception):
            raise self.verdict
        return self.verdict


def _request(execution_id: str = "e1") -> ScreeningRequest:
    return ScreeningRequest.model_validate(
        {
            "execution_id": execution_id,
            "correlation_id": "c",
            "change_id": "chg",
            "account_id": "ana",
            "document_url": "https://docs.example.gov/a.pdf",
            "technologies": ["gas boilers"],
            "parameters": ["NOx limit"],
        }
    )


def _service(
    tmp_path: Path,
    fetched: bytes | Exception,
    verdict: Verdict | Exception | None = None,
    repo: FakeRepo | None = None,
    max_chunks: int = 5,
) -> tuple[ScreeningService, FakeRepo, FakeScreener | None]:
    repo = repo or FakeRepo()
    screener = FakeScreener(verdict) if verdict is not None else None
    service = ScreeningService(
        FakeFetcher(fetched),
        ArtifactStore(tmp_path),
        repo,
        screener,
        "fake:model" if screener else None,
        max_pages=50,
        chunk_chars=40,
        max_chunks=max_chunks,
    )
    return service, repo, screener


def _screen(service: ScreeningService, execution_id: str = "e1") -> ScreeningResponse:
    return asyncio.run(service.screen(_request(execution_id)))


def test_relevant_document_is_screened_persisted_and_linked(tmp_path: Path) -> None:
    service, repo, _ = _service(tmp_path, RELEVANT_PDF, Verdict(True, "limit found", [FINDING]))
    result = _screen(service)
    assert result.status is ScreeningStatus.SCREENED and result.relevant is True
    assert result.findings == [FINDING]
    assert result.page_count == 2 and result.coverage_complete
    assert result.storage_ref == f"artifact://documents/{result.document_sha256}/document.pdf"
    assert ArtifactStore(tmp_path).get(result.storage_ref) == RELEVANT_PDF
    assert repo.links == {f"e1:{result.document_sha256}": result.screening_id}


def test_identical_document_reuses_screening(tmp_path: Path) -> None:
    service, repo, screener = _service(tmp_path, RELEVANT_PDF, Verdict(True, "ok", [FINDING]))
    first = _screen(service, "e1")
    second = _screen(service, "e2")
    assert screener is not None and len(screener.calls) == 1
    assert second.reused and second.screening_id == first.screening_id
    assert len(repo.links) == 2  # both changes linked to the document


def test_not_relevant_with_incomplete_coverage_needs_review(tmp_path: Path) -> None:
    pages = ["Title"] + [f"NOx limit section {i} " + "x" * 30 for i in range(5)]
    service, _, _ = _service(tmp_path, make_pdf(pages), Verdict(False, "nothing", []), max_chunks=2)
    result = _screen(service)
    assert result.relevant is None
    assert not result.coverage_complete


@pytest.mark.parametrize(
    ("fetched", "status"),
    [
        (DocumentRejected("not a PDF"), ScreeningStatus.UNSUPPORTED),
        (DownloadFailed("HTTP 404"), ScreeningStatus.FAILED),
        (make_pdf(["secret"], password="pw"), ScreeningStatus.UNSUPPORTED),
        (make_pdf(["", ""]), ScreeningStatus.NO_TEXT),
    ],
)
def test_unscreenable_documents_are_explicit_and_undecided(
    tmp_path: Path, fetched: bytes | Exception, status: ScreeningStatus
) -> None:
    service, _, screener = _service(tmp_path, fetched, Verdict(True, "never", []))
    result = _screen(service)
    assert result.status is status
    assert result.relevant is None
    assert result.error
    assert screener is not None and screener.calls == []


def test_llm_failure_is_failed_and_not_cached(tmp_path: Path) -> None:
    service, repo, _ = _service(tmp_path, RELEVANT_PDF, ScreeningFailed("timeout"))
    result = _screen(service)
    assert result.status is ScreeningStatus.FAILED and result.relevant is None
    assert repo.screenings == {}
    assert repo.links == {f"e1:{result.document_sha256}": None}  # still traceable


def test_missing_llm_configuration_is_failed(tmp_path: Path) -> None:
    service, _, _ = _service(tmp_path, RELEVANT_PDF, None)
    assert _screen(service).status is ScreeningStatus.FAILED


def test_document_size_is_observed(tmp_path: Path) -> None:
    from prometheus_client import REGISTRY

    before = REGISTRY.get_sample_value("ri_documents_document_bytes_count") or 0
    service, _, _ = _service(tmp_path, RELEVANT_PDF, Verdict(True, "ok", [FINDING]))
    _screen(service)
    assert REGISTRY.get_sample_value("ri_documents_document_bytes_count") == before + 1


def test_undecided_screenings_are_not_reused(tmp_path: Path) -> None:
    service, repo, screener = _service(tmp_path, RELEVANT_PDF, Verdict(None, "unsure", []))
    first = _screen(service, "e1")
    _screen(service, "e2")
    assert first.relevant is None and not first.reused
    assert screener is not None and len(screener.calls) == 2  # retried, not reused
    assert repo.screenings == {}
