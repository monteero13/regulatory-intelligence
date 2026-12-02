"""One real classification call through the configured LLM (opt-in, costs tokens).

Run: uv run --env-file .env pytest -m llm_live tests/integration -v
"""

import asyncio

import pytest

from contracts import ClassificationStatus
from orchestrator.classifier import RelevanceClassifier, structured
from orchestrator.domain import ChangeInput, ContextItem, ContextKind, RegulatoryContext
from orchestrator.llm import LLMSettings, build_chat_model

pytestmark = pytest.mark.llm_live


def test_configured_llm_returns_a_validated_classification() -> None:
    settings = LLMSettings()  # fails explicitly if LLM_* is incomplete
    classifier = RelevanceClassifier(
        structured(build_chat_model(settings)),
        settings.model_identifier,
        timeout_seconds=settings.timeout_seconds,
        max_attempts=settings.max_attempts,
        max_diff_chars=settings.max_diff_chars,
    )
    change = ChangeInput(
        change_id="live-test",
        source_url="https://www.example.gov/energy",
        summary="Emission limit for gas boilers lowered",
        diff=(
            "@@ -1 +1 @@\n"
            "-NOx limit for gas boilers: 5 mg/m3\n"
            "+NOx limit for gas boilers: 3 mg/m3\n"
        ),
    )
    context = RegulatoryContext(
        items=[
            ContextItem(kind=ContextKind.TECHNOLOGY, reference="t:1", content="gas boilers"),
            ContextItem(kind=ContextKind.PARAMETER, reference="p:1", content="NOx limit"),
        ]
    )
    result = asyncio.run(classifier.classify(change, context))
    assert result.status != ClassificationStatus.ERROR, result.error
    assert result.classifier == settings.model_identifier
