"""Investigation engine with a fake browser mimicking tests/fixtures/sites/regulator."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from browser.candidates import Candidate
from browser.investigator import DIALOG_FN, Investigator
from browser.playwright import PageInfo, PlaywrightError
from common.storage import ArtifactStore
from contracts.investigation import InvestigationRequest, InvestigationStatus, Scenario

SOURCE = "http://regulator/index.html"
DETAIL = "http://regulator/detail.html"

INDEX_SNAPSHOT = """- generic [ref=e1]:
  - button "View amendment details" [ref=e6]
  - img "Compliance timeline diagram" [ref=e9]:
    - 'button "Phase 1: 2027" [ref=e10]'
  - link "Read the full implementation guidance" [ref=e19]:
    - /url: /detail.html
  - link "Other agency" [ref=e20]:
    - /url: https://other.example/page
"""
DETAIL_SNAPSHOT = """- generic [ref=e1]:
  - link "Back to emission limits" [ref=e3]:
    - /url: /index.html
  - link "Implementation archive" [ref=e4]:
    - /url: /archive.html
"""


class FakeBrowser:
    def __init__(
        self, status: dict[str, int] | None = None, broken: frozenset[str] = frozenset()
    ) -> None:
        self.url = ""
        self.status = status or {}
        self.broken = broken
        self.modal_open = False
        self.diagram_text = ""
        self.navigations: list[str] = []

    async def navigate(self, url: str) -> PageInfo:
        if "dns-fail" in url:
            raise PlaywrightError("net::ERR_NAME_NOT_RESOLVED")
        self.url, self.modal_open, self.diagram_text = url, False, ""
        self.navigations.append(url)
        return PageInfo(url, "Title", self.status.get(url))

    async def click(self, target: str, element: str) -> PageInfo:
        if target in self.broken:
            raise PlaywrightError(f'"{target}" does not match any elements.')
        if target == "e6":
            self.modal_open = True
        if target == "e10":
            self.diagram_text = "Phase 1 (2027): new plants must comply with 3 mg/m3."
        return PageInfo(self.url, "Title", None)

    async def press_key(self, key: str) -> None:
        self.modal_open = False

    async def snapshot(self) -> str:
        return INDEX_SNAPSHOT if self.url == SOURCE else DETAIL_SNAPSHOT

    async def evaluate(self, function: str) -> Any:
        if function == DIALOG_FN:
            if not self.modal_open:
                return []
            return [
                {
                    "text": "The NOx limit for gas boilers is reduced from 5 mg/m3 to 3 mg/m3.",
                    "links": [{"text": "PDF", "href": "http://regulator/docs/amendment.pdf"}],
                }
            ]
        if self.url == SOURCE:
            return {
                "text": f"Emission limits\nView amendment details\n{self.diagram_text}",
                "links": [
                    {"text": "Guidance", "href": DETAIL},
                    {"text": "Other agency", "href": "https://other.example/page"},
                ],
            }
        return {
            "text": "Operators must report NOx quarterly.",
            "links": [{"text": "Annex I", "href": "http://regulator/docs/annex-1.pdf#page=2"}],
        }

    async def screenshot(self) -> bytes:
        return b"\x89PNG"


class FakeSelector:
    def __init__(self) -> None:
        self.calls = 0

    async def select(
        self, hints: list[str], candidates: list[Candidate], limit: int
    ) -> list[Candidate]:
        self.calls += 1
        return [c for c in candidates if c.name == "View amendment details"]


def _request(**overrides: Any) -> InvestigationRequest:
    data: dict[str, Any] = {
        "execution_id": "exec-1",
        "correlation_id": "c",
        "change_id": "chg",
        "account_id": "ana",
        "source_url": SOURCE,
        "hints": [],
    }
    return InvestigationRequest.model_validate(data | overrides)


def _run(tmp_path: Path, browser: FakeBrowser, selector: Any = None, **request: Any) -> Any:
    investigator = Investigator(ArtifactStore(tmp_path), selector)
    return asyncio.run(investigator.run(browser, _request(**request)))


def test_modal_scenario(tmp_path: Path) -> None:
    result = _run(tmp_path, FakeBrowser(), hints=["New amendment details"])
    assert result.status is InvestigationStatus.COMPLETED
    assert result.selection == "deterministic"
    modal = [e for e in result.extracted if e.scenario is Scenario.MODAL]
    assert "3 mg/m3" in modal[0].excerpt
    assert result.document_refs == ["http://regulator/docs/amendment.pdf"]
    assert len(result.screenshots) == 2  # page + modal
    assert (tmp_path / "screenshots" / "exec-1").is_dir()


def test_diagram_scenario_extracts_revealed_text_only(tmp_path: Path) -> None:
    result = _run(tmp_path, FakeBrowser(), hints=["Phase 1: 2027 deadline"])
    diagram = [e for e in result.extracted if e.scenario is Scenario.DIAGRAM]
    assert diagram[0].excerpt == "Phase 1 (2027): new plants must comply with 3 mg/m3."
    assert diagram[0].label == "Phase 1: 2027"


def test_dedicated_page_scenario(tmp_path: Path) -> None:
    browser = FakeBrowser()
    result = _run(tmp_path, browser, hints=["Full implementation guidance updated"])
    pages = [e for e in result.extracted if e.scenario is Scenario.DEDICATED_PAGE]
    assert pages[0].page_url == DETAIL and pages[0].depth == 1
    assert "http://regulator/docs/annex-1.pdf" in result.document_refs  # fragment removed
    assert "https://other.example/page" in result.discovered_urls
    assert not any("other.example" in url for url in browser.navigations)  # never visited


def test_source_http_error_fails(tmp_path: Path) -> None:
    result = _run(tmp_path, FakeBrowser(status={SOURCE: 404}))
    assert result.status is InvestigationStatus.FAILED
    assert result.error == "HTTP 404"


def test_source_network_error_fails(tmp_path: Path) -> None:
    result = _run(tmp_path, FakeBrowser(), source_url="http://dns-fail.invalid/")
    assert result.status is InvestigationStatus.FAILED
    assert "ERR_NAME_NOT_RESOLVED" in (result.error or "")


def test_resource_budget_is_shared_and_enforced(tmp_path: Path) -> None:
    browser = FakeBrowser()
    hints = ["amendment details", "Phase 1: 2027", "implementation guidance"]
    result = _run(tmp_path, browser, hints=hints, max_resources=2)  # source page + 1 action
    clicks = [s for s in result.navigation if s.action == "click"]
    assert len(clicks) == 1
    assert browser.navigations == [SOURCE]


def test_depth_zero_never_leaves_source_page(tmp_path: Path) -> None:
    browser = FakeBrowser()
    _run(tmp_path, browser, hints=["implementation guidance"], max_depth=0)
    assert browser.navigations == [SOURCE]


def test_visited_urls_are_deduplicated(tmp_path: Path) -> None:
    browser = FakeBrowser()
    # Detail page links back to the source ("emission limits") and to an archive.
    result = _run(tmp_path, browser, hints=["implementation guidance", "emission limits archive"])
    assert browser.navigations.count(SOURCE) == 1
    assert any(s.outcome == "skipped" and s.target == SOURCE for s in result.navigation)
    assert "http://regulator/archive.html" in browser.navigations  # depth 2, same site


def test_llm_selector_used_only_without_deterministic_match(tmp_path: Path) -> None:
    selector = FakeSelector()
    result = _run(tmp_path, FakeBrowser(), selector, hints=["unrelated words"])
    assert selector.calls == 1
    assert result.selection == "llm"
    assert any(e.scenario is Scenario.MODAL for e in result.extracted)

    selector = FakeSelector()
    _run(tmp_path, FakeBrowser(), selector, hints=["amendment details"])
    assert selector.calls == 0


def test_failed_interaction_does_not_stop_investigation(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        FakeBrowser(broken=frozenset({"e6"})),
        hints=["amendment details", "Phase 1: 2027"],
    )
    assert result.status is InvestigationStatus.COMPLETED
    assert any(s.action == "click" and s.outcome == "error" for s in result.navigation)
    assert any(e.scenario is Scenario.DIAGRAM for e in result.extracted)


@pytest.mark.parametrize("hints", [[], ["nothing matches"]])
def test_no_match_and_no_selector_captures_source_page_only(
    tmp_path: Path, hints: list[str]
) -> None:
    result = _run(tmp_path, FakeBrowser(), hints=hints)
    assert result.selection == "none"
    assert [e.scenario for e in result.extracted] == [Scenario.PAGE]


def test_changed_item_linking_a_document_is_the_detail_document(tmp_path: Path) -> None:
    class NoticeList(FakeBrowser):
        async def snapshot(self) -> str:
            if self.url != SOURCE:
                return await super().snapshot()
            return """- generic [ref=e1]:
  - link "Public consultation on the 2 GHz band" [ref=e2]:
    - /url: /docs/2ghz-mss.pdf
  - link "Registration of four technical codes" [ref=e3]:
    - /url: /docs/technical-codes.pdf
"""

    browser = NoticeList()
    result = _run(tmp_path, browser, hints=["Public consultation on the 2 GHz band for MSS"])
    assert result.detail_document_refs == ["http://regulator/docs/2ghz-mss.pdf"]
    assert result.document_refs == []  # list-page documents are not attached to the change
    assert browser.navigations == [SOURCE]  # documents are never opened by the browser
