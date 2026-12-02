"""Screening agent against the real regulatory-pdf MCP server (in memory) and a scripted model."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from mcp.client.client import Client
from test_documents_pdf_tools import FRENCH, FakeFetcher, library
from test_documents_service import FakeRepo, _request

from common.storage import ArtifactStore
from contracts.screening import Finding, FindingKind, ScreeningStatus
from documents.agent import PdfScreeningAgent
from documents.mcp_server import build_server
from documents.screener import LLMScreening
from documents.service import ScreeningService

TECH, PARAMS = ["gas boilers"], ["NOx limit"]


def _call(name: str, args: dict[str, Any], n: int) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"c{n}"}])


class _Verdict:
    def __init__(self, verdict: LLMScreening) -> None:
        self.verdict = verdict

    async def ainvoke(self, messages: Sequence[BaseMessage], /) -> LLMScreening:
        return self.verdict


class ScriptedModel:
    """Tool-calling steps, then a structured verdict."""

    def __init__(self, steps: list[AIMessage], verdict: LLMScreening) -> None:
        self.steps = steps
        self.verdict = verdict
        self.seen: list[Sequence[BaseMessage]] = []
        self.bound_tools: list[str] = []

    def bind_tools(self, tools: Sequence[dict[str, Any]]) -> "ScriptedModel":
        self.bound_tools = [t["function"]["name"] for t in tools]
        return self

    def with_structured_output(self, schema: type[LLMScreening]) -> "_Verdict":
        return _Verdict(self.verdict)

    async def ainvoke(self, messages: Sequence[BaseMessage], /) -> Any:
        self.seen.append(messages)
        return self.steps.pop(0) if self.steps else AIMessage("done")


def _agent(tmp_path: Path, model: ScriptedModel, max_calls: int = 6) -> PdfScreeningAgent:
    @asynccontextmanager
    async def connect() -> AsyncIterator[Client]:
        async with Client(build_server(library(tmp_path))) as client:
            yield client

    return PdfScreeningAgent(model, connect, max_tool_calls=max_calls, timeout_seconds=30)


def _document_id(tmp_path: Path) -> str:
    return asyncio.run(
        library(tmp_path).open_document("https://regulator.example/a.pdf")
    ).document_id


RELEVANT = LLMScreening(
    relevant=True,
    explanation="NOx emission limit for gas boilers lowered",
    findings=[
        Finding(
            kind=FindingKind.PARAMETER,
            value="NOx limit",
            quote="valeur limite d'émission de NOx",
            page=3,
        ),
        Finding(
            kind=FindingKind.THRESHOLD,
            value="3 mg/m3",
            quote="abaissée de 5 mg/m3 à 3 mg/m3",
            page=3,
        ),
    ],
)


def test_agent_finds_relevance_in_another_language(tmp_path: Path) -> None:
    doc = _document_id(tmp_path)
    model = ScriptedModel(
        [
            _call("search_text", {"query": "chaudières à gaz"}, 1),
            _call("get_page_text", {"start_page": 3}, 2),
        ],
        RELEVANT,
    )
    verdict, pages = asyncio.run(_agent(tmp_path, model).screen(doc, 15, TECH, PARAMS))
    assert verdict.relevant is True and len(verdict.findings) == 2
    assert pages == [2, 3]
    assert set(model.bound_tools) == {
        "get_pdf_info",
        "get_table_of_contents",
        "search_text",
        "get_page_text",
    }


def test_fabricated_quotes_are_rejected(tmp_path: Path) -> None:
    doc = _document_id(tmp_path)
    invented = LLMScreening(
        relevant=True,
        explanation="made up",
        findings=[
            Finding(kind=FindingKind.THRESHOLD, value="1 mg/m3", quote="limite de 1 mg/m3", page=3)
        ],
    )
    model = ScriptedModel([_call("get_page_text", {"start_page": 3}, 1)], invented)
    verdict, _ = asyncio.run(_agent(tmp_path, model).screen(doc, 15, TECH, PARAMS))
    assert verdict.relevant is None and verdict.findings == []


def test_budget_is_enforced(tmp_path: Path) -> None:
    doc = _document_id(tmp_path)
    greedy = [_call("get_page_text", {"start_page": p}, p) for p in range(1, 15)]
    model = ScriptedModel(greedy, RELEVANT)
    asyncio.run(_agent(tmp_path, model, max_calls=3).screen(doc, 15, TECH, PARAMS))
    assert len(greedy) == 11  # only 3 tool-calling steps consumed


def test_agent_cannot_switch_documents(tmp_path: Path) -> None:
    doc = _document_id(tmp_path)
    model = ScriptedModel(
        [_call("get_page_text", {"start_page": 3, "document_id": "f" * 64}, 1)], RELEVANT
    )
    verdict, pages = asyncio.run(_agent(tmp_path, model).screen(doc, 15, TECH, PARAMS))
    assert pages == [3] and verdict.relevant is True  # forced to the service's document


class NeverRelevant:
    """Fast-path screener that would miss the French document."""

    async def screen(self, chunks: Any, technologies: Any, parameters: Any) -> Any:
        from documents.screener import Verdict

        return Verdict(False, "no department terms on the first page", [])


def test_service_routes_unmatched_terms_to_the_agent(tmp_path: Path) -> None:
    model = ScriptedModel(
        [_call("search_text", {"query": "NOx"}, 1), _call("get_page_text", {"start_page": 3}, 2)],
        RELEVANT,
    )
    service = ScreeningService(
        FakeFetcher(FRENCH),
        ArtifactStore(tmp_path),
        FakeRepo(),
        NeverRelevant(),
        "fake:model",
        max_pages=50,
        chunk_chars=6_000,
        max_chunks=8,
        agent=_agent(tmp_path, model),
    )
    result = asyncio.run(service.screen(_request()))
    assert result.status is ScreeningStatus.SCREENED
    assert result.method == "agent" and result.relevant is True
    assert result.prompt_version == "screen_document_agent/v1"
    assert result.pages_screened == [3]
