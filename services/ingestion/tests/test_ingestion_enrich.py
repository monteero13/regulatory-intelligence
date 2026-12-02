"""PageCrawl details per change, from responses shaped after the official OpenAPI spec."""

import asyncio
from pathlib import Path

import httpx
from pydantic import SecretStr

from common.storage import ArtifactStore
from ingestion.enrich import collect_details
from ingestion.pagecrawl import PageCrawlClient, PageCrawlHistory

HISTORY = {
    "id": 7,
    "slug": "sirim-announcements-a1b2",
    "url": "https://regulator.example/announcements",
    "elements": [{"id": 5101, "label": "Announcements", "type": "text"}],
    "checks": [
        {
            "id": 30,
            "status": "notified",
            "created_at": "2026-12-02T10:00:00Z",
            "ai_summary": "New type approval guideline published",
            "priority_score": "81.50",
            "visual_diff": 12,
            "elements": {
                "5101": {
                    "element_id": 5101,
                    "contents": "Guideline TA-2026 published",
                    "changed": 1,
                    "difference": 40,
                }
            },
        },
        {
            "id": 20,
            "status": "ok",
            "created_at": "2026-11-30T10:00:00Z",
            "elements": {
                "5101": {"element_id": 5101, "contents": "Guideline TA-2025", "changed": 0}
            },
        },
        {"id": 10, "status": "initial", "created_at": "2026-11-01T10:00:00Z", "elements": []},
    ],
}


def _client(missing: set[str]) -> PageCrawlClient:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if any(path.endswith(m) for m in missing):
            return httpx.Response(404, json={"message": "Not Found"})
        if path.endswith("before-after.jpg"):
            return httpx.Response(
                200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"}
            )
        if path.endswith("diff.png") or path.endswith("/diff"):
            return httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})
        if path.endswith("diff.markdown"):
            return httpx.Response(200, text="~~TA-2025~~ **TA-2026 published**")
        return httpx.Response(500)

    http = httpx.AsyncClient(
        base_url="https://pagecrawl.test", transport=httpx.MockTransport(handle)
    )
    return PageCrawlClient(http, SecretStr("t"), max_retries=0)


def _details(tmp_path: Path, missing: set[str] = frozenset()) -> dict:  # type: ignore[type-arg,assignment]
    history = PageCrawlHistory.model_validate(HISTORY)
    return asyncio.run(
        collect_details(
            _client(set(missing)),
            ArtifactStore(tmp_path),
            "chg-1",
            history,
            history.checks[0],
            history.checks[1],
        )
    )


def test_initial_check_with_empty_elements_list_parses() -> None:
    assert PageCrawlHistory.model_validate(HISTORY).checks[2].elements == {}


def test_details_include_scores_before_after_text_markdown_and_images(tmp_path: Path) -> None:
    details = _details(tmp_path)
    assert details["priority_score"] == "81.50" and details["visual_diff"] == 12
    assert details["app_url"] == "https://pagecrawl.io/app/pages/sirim-announcements-a1b2"
    [element] = details["elements"]
    assert element["label"] == "Announcements" and element["changed"]
    assert (
        element["before"] == "Guideline TA-2025"
        and element["after"] == "Guideline TA-2026 published"
    )
    assert "TA-2026" in details["diff_markdown"]
    store = ArtifactStore(tmp_path)
    assert store.get(details["images"]["before_after"]) == b"\xff\xd8jpeg"
    assert details["images"]["before_after"].endswith("before_after.jpg")
    assert details["images"]["diff_card"].endswith(".png") and details["errors"] == []


def test_missing_pieces_are_none_not_failures(tmp_path: Path) -> None:
    details = _details(tmp_path, {"before-after.jpg", "diff.markdown"})
    assert details["images"]["before_after"] is None and details["diff_markdown"] is None
    assert details["images"]["visual_diff"] is not None


def test_placeholder_before_after_is_treated_as_unavailable(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})

    client = PageCrawlClient(
        httpx.AsyncClient(base_url="https://x", transport=httpx.MockTransport(handle)),
        SecretStr("t"),
    )
    assert asyncio.run(client.get_image("before_after", 7, 30)) is None


def test_errors_are_recorded_without_raising(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Unauthenticated."})

    client = PageCrawlClient(
        httpx.AsyncClient(base_url="https://x", transport=httpx.MockTransport(handle)),
        SecretStr("t"),
        max_retries=0,
    )
    history = PageCrawlHistory.model_validate(HISTORY)
    details = asyncio.run(
        collect_details(client, ArtifactStore(tmp_path), "c", history, history.checks[0], None)
    )
    assert len(details["errors"]) == 4 and details["elements"][0]["before"] is None
