import asyncio
from pathlib import Path

import pytest
from orchestrator_fakes import change
from pydantic import ValidationError

from orchestrator.knowledge import StaticKnowledgeProvider

EXAMPLE = Path(__file__).parents[3] / "infrastructure" / "knowledge" / "example-context.json"


def test_example_context_file_is_valid() -> None:
    context = asyncio.run(StaticKnowledgeProvider(EXAMPLE).retrieve(change()))
    assert {item.reference for item in context.items} >= {"example:parameter:nox-limit"}


def test_invalid_file_fails_fast(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"items": [{"kind": "UNKNOWN"}]}')
    with pytest.raises(ValidationError):
        StaticKnowledgeProvider(bad)


PROFILE = Path(__file__).parents[3] / "infrastructure" / "knowledge" / "department-profile.json"


def test_department_profile_is_valid_and_compact() -> None:
    from contracts.screening import MAX_CONTEXT_TERMS
    from orchestrator.domain import ContextKind
    from orchestrator.nodes import MAX_CONTEXT_ITEMS, knowledge_terms

    context = asyncio.run(StaticKnowledgeProvider(PROFILE).retrieve(change()))
    assert len(context.items) <= MAX_CONTEXT_ITEMS
    assert sum(len(i.content) for i in context.items) < 8_000  # ~2K tokens at most
    technologies = knowledge_terms(context, ContextKind.TECHNOLOGY)
    parameters = knowledge_terms(context, ContextKind.PARAMETER)
    assert {"radio equipment", "homologación", "type approval"} <= {
        t.casefold() for t in technologies + parameters
    }
    assert len(technologies) <= MAX_CONTEXT_TERMS and len(parameters) <= MAX_CONTEXT_TERMS


def test_knowledge_terms_split_synonyms_and_drop_short_or_duplicate() -> None:
    from orchestrator.domain import ContextItem, ContextKind, RegulatoryContext
    from orchestrator.nodes import knowledge_terms

    context = RegulatoryContext(
        items=[
            ContextItem(
                kind=ContextKind.PARAMETER, reference="p", content="SAR / RF exposure; EMF / ab"
            ),
            ContextItem(
                kind=ContextKind.PARAMETER, reference="q", content="rf exposure / labelling"
            ),
            ContextItem(kind=ContextKind.TECHNOLOGY, reference="t", content="Wi-Fi"),
        ]
    )
    assert knowledge_terms(context, ContextKind.PARAMETER) == [
        "SAR",
        "RF exposure",
        "EMF",
        "labelling",
    ]
