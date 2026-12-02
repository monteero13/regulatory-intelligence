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
