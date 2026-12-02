"""Browser investigation against the real Playwright MCP and the fixture regulatory site.

Run: docker compose --profile test up -d --build
     uv run --env-file .env pytest -m integration tests/integration -v
The fixture site is reachable from the Playwright container as http://fixture-site/.
"""

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from browser.investigator import Investigator
from browser.playwright import open_session
from common.storage import ArtifactStore
from contracts.investigation import (
    InvestigationRequest,
    InvestigationResponse,
    InvestigationStatus,
    Scenario,
)

pytestmark = pytest.mark.integration

PLAYWRIGHT_MCP = "http://127.0.0.1:8931/mcp"
SITE = "http://fixture-site"


def _request(hints: list[str], path: str = "/index.html", **extra: Any) -> InvestigationRequest:
    return InvestigationRequest.model_validate(
        {
            "execution_id": "it-exec",
            "correlation_id": "it-corr",
            "change_id": "it-change",
            "account_id": "ana",
            "source_url": f"{SITE}{path}",
            "hints": hints,
        }
        | extra
    )


def _investigate(tmp_path: Path, request: InvestigationRequest) -> InvestigationResponse:
    async def run() -> InvestigationResponse:
        async with open_session(PLAYWRIGHT_MCP, call_timeout_seconds=30) as browser:
            return await Investigator(ArtifactStore(tmp_path), None).run(browser, request)

    return asyncio.run(run())


def _of(result: InvestigationResponse, scenario: Scenario) -> list[Any]:
    return [e for e in result.extracted if e.scenario is scenario]


def test_modal_scenario(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    result = _investigate(tmp_path, _request(["View amendment details updated"]))
    assert result.status is InvestigationStatus.COMPLETED
    modal = _of(result, Scenario.MODAL)
    assert "reduced from 5 mg/m3 to 3 mg/m3" in modal[0].excerpt
    assert f"{SITE}/docs/amendment-2026-14.pdf" in result.document_refs
    assert len(result.screenshots) >= 2
    assert all(store.get(s.storage_ref).startswith(b"\x89PNG") for s in result.screenshots)
    assert store.get(modal[0].content_ref).decode().startswith("Amendment 2026/14 details")


def test_diagram_scenario(tmp_path: Path) -> None:
    result = _investigate(tmp_path, _request(["Phase 1: 2027 deadline added"]))
    diagram = _of(result, Scenario.DIAGRAM)
    assert diagram[0].label == "Phase 1: 2027"
    assert "new plants must comply with 3 mg/m3" in diagram[0].excerpt


def test_dedicated_page_scenario(tmp_path: Path) -> None:
    result = _investigate(tmp_path, _request(["Read the full implementation guidance"]))
    pages = _of(result, Scenario.DEDICATED_PAGE)
    assert pages[0].page_url == f"{SITE}/detail.html"
    assert "report NOx measurements quarterly" in pages[0].excerpt
    assert {f"{SITE}/docs/guidance-annex-1.pdf", f"{SITE}/docs/guidance-annex-2.pdf"} <= set(
        result.document_refs
    )


def test_missing_source_page_fails(tmp_path: Path) -> None:
    result = _investigate(tmp_path, _request([], path="/missing.html"))
    assert result.status is InvestigationStatus.FAILED
    assert result.error == "HTTP 404"


def test_resource_limit_with_real_browser(tmp_path: Path) -> None:
    hints = ["View amendment details", "Phase 1: 2027", "full implementation guidance"]
    result = _investigate(tmp_path, _request(hints, max_resources=2))
    assert len([s for s in result.navigation if s.action == "click" and s.outcome == "ok"]) == 1
    assert not _of(result, Scenario.DEDICATED_PAGE)


def test_browser_service_api_end_to_end() -> None:
    response = httpx.post(
        "http://localhost:8003/v1/investigations",
        json=_request(["View amendment details"]).model_dump(mode="json"),
        timeout=120,
    )
    assert response.status_code == 200, response.text
    result = InvestigationResponse.model_validate(response.json())
    assert result.status is InvestigationStatus.COMPLETED
    assert all(
        s.storage_ref.startswith("artifact://screenshots/it-exec/") for s in result.screenshots
    )


def test_orchestrator_client_against_real_browser_service() -> None:
    from orchestrator.browser_client import HttpInvestigator
    from orchestrator.nodes import summarize_investigation

    async def run() -> InvestigationResponse:
        async with httpx.AsyncClient(base_url="http://localhost:8003", timeout=120) as http:
            return await HttpInvestigator(http).investigate(_request(["Phase 1: 2027"]))

    result = asyncio.run(run())
    summary = summarize_investigation(result)
    assert summary["status"] == "COMPLETED"
    assert any(e["scenario"] == "DIAGRAM" for e in summary["extracted"])
    assert all(ref.startswith("artifact://") for ref in summary["screenshot_refs"])
