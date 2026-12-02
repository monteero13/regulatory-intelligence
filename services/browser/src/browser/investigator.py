"""Bounded investigation of a changed page: modal, diagram and dedicated page (ADR 0009).

Limits (CLAUDE.md §6): max depth 3, max 10 resources per execution, shared across every page
and interaction of the execution; canonical URL deduplication; same-site navigation only.
Documents are recorded as references and never opened here (documents service, Phase 5).
"""

import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from browser.candidates import (
    Candidate,
    CandidateKind,
    canonical_url,
    extract_candidates,
    is_document,
    rank,
    same_site,
)
from browser.playwright import PageInfo, PlaywrightError
from browser.selector import LLMCandidateSelector
from common.storage import ArtifactStore
from contracts.investigation import (
    MAX_EXCERPT_CHARS,
    MAX_RESOURCES,
    ExtractedContent,
    InvestigationRequest,
    InvestigationResponse,
    InvestigationStatus,
    NavigationStep,
    Scenario,
    Screenshot,
)

logger = logging.getLogger(__name__)

LINKS_JS = (
    "[...root.querySelectorAll('a[href]')].map(a => ({text: a.innerText.trim(), href: a.href}))"
)

PAGE_CONTENT_FN = f"""() => {{
  const root = document;
  return {{text: document.body.innerText, links: {LINKS_JS}}};
}}"""

# Open dialogs only: hidden elements have no client rects.
DIALOG_FN = f"""() => [
  ...document.querySelectorAll('[role=dialog], dialog[open], [aria-modal=true]')
]
  .filter(e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden')
  .map(root => ({{text: root.innerText, links: {LINKS_JS}}}))"""


class Browser(Protocol):
    async def navigate(self, url: str) -> PageInfo: ...
    async def click(self, target: str, element: str) -> PageInfo: ...
    async def press_key(self, key: str) -> None: ...
    async def snapshot(self) -> str: ...
    async def evaluate(self, function: str) -> Any: ...
    async def screenshot(self) -> bytes: ...


@dataclass
class _Run:
    """Execution-level state: one shared budget for the whole investigation."""

    request: InvestigationRequest
    source_url: str
    steps: list[NavigationStep] = field(default_factory=list)
    screenshots: list[Screenshot] = field(default_factory=list)
    extracted: list[ExtractedContent] = field(default_factory=list)
    discovered: dict[str, None] = field(default_factory=dict)
    documents: dict[str, None] = field(default_factory=dict)
    detail_documents: dict[str, None] = field(default_factory=dict)
    visited: set[str] = field(default_factory=set)
    resources: int = 0
    selection: str = "none"

    def budget_left(self) -> bool:
        return self.resources < self.request.max_resources

    def spend(self) -> None:
        self.resources += 1

    def step(self, action: str, target: str, depth: int, outcome: str, detail: str = "") -> int:
        number = len(self.steps) + 1
        self.steps.append(
            NavigationStep(
                step=number,
                action=action,
                target=target[:300],
                depth=depth,
                outcome=outcome,
                detail=detail[:300],
            )
        )
        return number


class Investigator:
    def __init__(
        self,
        store: ArtifactStore,
        selector: LLMCandidateSelector | None,
        max_actions_per_page: int = 3,
    ) -> None:
        self._store = store
        self._selector = selector
        self._max_actions = max_actions_per_page

    async def run(self, browser: Browser, request: InvestigationRequest) -> InvestigationResponse:
        run = _Run(request=request, source_url=canonical_url(str(request.source_url)))
        try:
            info = await browser.navigate(run.source_url)
        except PlaywrightError as exc:
            run.step("navigate", run.source_url, 0, "error", str(exc))
            return self._response(run, InvestigationStatus.FAILED, str(exc))
        if info.http_status is not None and info.http_status >= 400:
            run.step("navigate", run.source_url, 0, "error", f"HTTP {info.http_status}")
            return self._response(run, InvestigationStatus.FAILED, f"HTTP {info.http_status}")
        run.step("navigate", run.source_url, 0, "ok")
        run.visited.add(run.source_url)
        run.spend()

        await self._capture_page(browser, run, run.source_url, 0, Scenario.PAGE, info.title or "")
        queue: deque[tuple[str, int]] = deque()
        for candidate in await self._choose(browser, run, run.source_url, allow_llm=True):
            if not run.budget_left():
                break
            if candidate.kind is CandidateKind.MODAL_TRIGGER:
                await self._open_modal(browser, run, candidate)
            elif candidate.kind is CandidateKind.DIAGRAM_ELEMENT:
                await self._explore_diagram(browser, run, candidate)
            elif candidate.url and is_document(candidate.url):
                # The changed item links straight to a document: that document is the detail view.
                run.detail_documents[candidate.url] = None
                run.step("detail_document", candidate.url, 1, "ok", candidate.name)
            elif candidate.url:
                queue.append((candidate.url, 1))

        while queue and run.budget_left():
            url, depth = queue.popleft()
            if url in run.visited or depth > request.max_depth:
                run.step("navigate", url, depth, "skipped", "visited or beyond max depth")
                continue
            await self._visit(browser, run, url, depth, queue)
        return self._response(run, InvestigationStatus.COMPLETED)

    async def _choose(
        self, browser: Browser, run: _Run, page_url: str, *, allow_llm: bool
    ) -> list[Candidate]:
        allow_documents = allow_llm  # only on the source page: the changed item itself
        try:
            candidates = extract_candidates(await browser.snapshot(), page_url)
        except PlaywrightError as exc:
            run.step("snapshot", page_url, 0, "error", str(exc))
            return []
        usable = [
            c
            for c in candidates
            if c.kind is not CandidateKind.LINK
            or (c.url and is_document(c.url) and allow_documents)
            or (c.url and same_site(c.url, run.source_url) and not is_document(c.url))
        ]
        ranked = [c for c, _ in rank(usable, run.request.hints)][: self._max_actions]
        if ranked:
            run.selection = "deterministic" if run.selection == "none" else run.selection
            return ranked
        if allow_llm and self._selector is not None:
            chosen = await self._selector.select(run.request.hints, usable, self._max_actions)
            if chosen:
                run.selection = "llm"
            return chosen
        return []

    async def _visit(
        self, browser: Browser, run: _Run, url: str, depth: int, queue: deque[tuple[str, int]]
    ) -> None:
        try:
            info = await browser.navigate(url)
        except PlaywrightError as exc:
            run.step("navigate", url, depth, "error", str(exc))
            return
        run.visited.add(url)
        run.spend()
        if info.http_status is not None and info.http_status >= 400:
            run.step("navigate", url, depth, "error", f"HTTP {info.http_status}")
            return
        run.step("navigate", url, depth, "ok")
        await self._capture_page(
            browser, run, url, depth, Scenario.DEDICATED_PAGE, info.title or url
        )
        if depth < run.request.max_depth:
            for candidate in await self._choose(browser, run, url, allow_llm=False):
                if candidate.kind is CandidateKind.LINK and candidate.url:
                    queue.append((candidate.url, depth + 1))

    async def _capture_page(
        self, browser: Browser, run: _Run, url: str, depth: int, scenario: Scenario, label: str
    ) -> None:
        try:
            content = await browser.evaluate(PAGE_CONTENT_FN)
        except PlaywrightError as exc:
            run.step("extract", url, depth, "error", str(exc))
            return
        # Documents of the source page belong to every item of the list: only the one the
        # changed item points to counts (detail document); the rest are just discovered.
        self._record_links(run, content.get("links", []), url, attach=scenario is not Scenario.PAGE)
        self._extract(run, scenario, url, depth, label, str(content.get("text", "")))
        await self._screenshot(browser, run, url, depth)

    async def _open_modal(self, browser: Browser, run: _Run, candidate: Candidate) -> None:
        url = run.source_url
        try:
            await browser.click(candidate.ref, candidate.name)
            dialogs = await browser.evaluate(DIALOG_FN)
        except PlaywrightError as exc:
            run.step("click", candidate.name, 0, "error", str(exc))
            return
        run.spend()
        run.step("click", candidate.name, 0, "ok", f"{len(dialogs)} open dialog(s)")
        for dialog in dialogs:
            self._record_links(run, dialog.get("links", []), url)
        text = "\n\n".join(str(d.get("text", "")) for d in dialogs) or "(no dialog content found)"
        self._extract(run, Scenario.MODAL, url, 0, candidate.name, text)
        await self._screenshot(browser, run, url, 0)
        try:
            await browser.press_key("Escape")
        except PlaywrightError:
            logger.info("Escape did not close the dialog; continuing")

    async def _explore_diagram(self, browser: Browser, run: _Run, candidate: Candidate) -> None:
        url = run.source_url
        try:
            before = str((await browser.evaluate(PAGE_CONTENT_FN)).get("text", ""))
            await browser.click(candidate.ref, candidate.name)
            after = await browser.evaluate(PAGE_CONTENT_FN)
        except PlaywrightError as exc:
            run.step("click", candidate.name, 0, "error", str(exc))
            return
        run.spend()
        seen = set(before.splitlines())
        revealed = [line for line in str(after.get("text", "")).splitlines() if line not in seen]
        run.step("click", candidate.name, 0, "ok", f"{len(revealed)} new line(s)")
        self._record_links(run, after.get("links", []), url)
        text = "\n".join(revealed) or "(no new visible text)"
        self._extract(run, Scenario.DIAGRAM, url, 0, candidate.name, text)
        await self._screenshot(browser, run, url, 0)

    def _record_links(
        self, run: _Run, links: list[dict[str, Any]], page_url: str, *, attach: bool = True
    ) -> None:
        for link in links:
            href = link.get("href")
            if not isinstance(href, str) or not href.startswith(("http://", "https://")):
                continue
            url = canonical_url(href, page_url)
            if is_document(url):
                if not attach:
                    run.discovered[url] = None
                elif len(run.documents) < MAX_RESOURCES:
                    run.documents[url] = None
            elif url != run.source_url:
                run.discovered[url] = None

    def _extract(
        self, run: _Run, scenario: Scenario, url: str, depth: int, label: str, text: str
    ) -> None:
        step = run.step("extract", url, depth, "ok", scenario)
        ref = self._store.put(
            "extracted", run.request.execution_id, f"step-{step}.txt", text.encode()
        )
        run.extracted.append(
            ExtractedContent(
                scenario=scenario,
                page_url=url,
                depth=depth,
                step=step,
                label=label[:300],
                excerpt=text[:MAX_EXCERPT_CHARS],
                content_ref=ref,
            )
        )

    async def _screenshot(self, browser: Browser, run: _Run, url: str, depth: int) -> None:
        try:
            image = await browser.screenshot()
        except PlaywrightError as exc:
            run.step("screenshot", url, depth, "error", str(exc))
            return
        step = run.step("screenshot", url, depth, "ok")
        screenshot_id = uuid4().hex
        ref = self._store.put(
            "screenshots", run.request.execution_id, f"{screenshot_id}.png", image
        )
        run.screenshots.append(
            Screenshot(
                screenshot_id=screenshot_id,
                storage_ref=ref,
                page_url=url,
                depth=depth,
                step=step,
                captured_at=datetime.now(UTC),
            )
        )

    def _response(
        self, run: _Run, status: InvestigationStatus, error: str | None = None
    ) -> InvestigationResponse:
        return InvestigationResponse(
            execution_id=run.request.execution_id,
            status=status,
            screenshots=run.screenshots,
            extracted=run.extracted,
            discovered_urls=list(run.discovered),
            document_refs=list(run.documents),
            detail_document_refs=list(run.detail_documents),
            navigation=run.steps,
            selection=run.selection,
            error=error,
        )
