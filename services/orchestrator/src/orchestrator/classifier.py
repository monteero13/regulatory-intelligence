"""Semantic relevance classification (ROADMAP Phase 2, step 3).

Technical failures become ERROR (never NOT_RELEVANT). Claims the model cannot back with
verbatim evidence from the input become PENDING_REVIEW.
"""

import asyncio
import logging
from collections.abc import Sequence
from typing import Any, Literal, Protocol

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from pydantic import BaseModel, Field, ValidationError

from common.llm_audit import llm_purpose
from common.text import normalize_for_match
from contracts import ClassificationStatus
from orchestrator.domain import (
    ChangeInput,
    ClassificationResult,
    Confidence,
    Evidence,
    NextAction,
    RegulatoryContext,
)
from orchestrator.prompts.classify_relevance import (
    PROMPT_VERSION,
    REASSESS_PROMPT_VERSION,
    build_messages,
    build_reassessment_messages,
)

logger = logging.getLogger(__name__)


class LLMClassification(BaseModel):
    """Structured output requested from the model (subset of statuses it may decide)."""

    status: Literal["RELEVANT", "NOT_RELEVANT", "AMBIGUOUS"]
    explanation: str = Field(min_length=1)
    evidence: list[Evidence]
    related_technologies: list[str]
    related_parameters: list[str]
    confidence: Confidence
    recommended_next_action: Literal["PERSIST", "INVESTIGATE", "SCREEN_DOCUMENTS", "HUMAN_REVIEW"]


class StructuredModel(Protocol):
    async def ainvoke(self, input: Sequence[BaseMessage], /) -> Any: ...


def structured(model: BaseChatModel) -> StructuredModel:
    runnable: StructuredModel = model.with_structured_output(LLMClassification)
    return runnable


class RelevanceClassifier:
    def __init__(
        self,
        model: StructuredModel,
        model_identifier: str,
        *,
        timeout_seconds: float,
        max_attempts: int,
        max_diff_chars: int,
    ) -> None:
        self._model = model
        self._model_id = model_identifier
        self._timeout = timeout_seconds
        self._max_attempts = max_attempts
        self._max_diff_chars = max_diff_chars

    async def classify(
        self, change: ChangeInput, context: RegulatoryContext
    ) -> ClassificationResult:
        """Initial classification from the detected change only."""
        messages = build_messages(change, context, self._max_diff_chars)
        return await self._run(messages, "classify_relevance", PROMPT_VERSION, change, context, [])

    async def reassess(
        self,
        change: ChangeInput,
        context: RegulatoryContext,
        initial: ClassificationResult,
        evidence: list[tuple[str, str]],
    ) -> ClassificationResult:
        """Final classification with the investigated detail view and screened documents.
        `evidence`: (label, text) pairs; quotes may come from them too."""
        messages = build_reassessment_messages(
            change, context, initial, evidence, self._max_diff_chars
        )
        texts = [text for _, text in evidence]
        return await self._run(
            messages, "reassess_with_evidence", REASSESS_PROMPT_VERSION, change, context, texts
        )

    async def _run(
        self,
        messages: Sequence[BaseMessage],
        purpose: str,
        prompt_version: str,
        change: ChangeInput,
        context: RegulatoryContext,
        extra_corpus: list[str],
    ) -> ClassificationResult:
        last_error = ""
        for attempt in range(1, self._max_attempts + 1):
            try:
                async with asyncio.timeout(self._timeout):
                    with llm_purpose(purpose, prompt_version):
                        raw = await self._model.ainvoke(messages)
                output = (
                    raw
                    if isinstance(raw, LLMClassification)
                    else LLMClassification.model_validate(raw)
                )
            except (TimeoutError, ValidationError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"[:500]
            except Exception as exc:
                # Provider/network errors: recorded as a technical failure, never as irrelevance.
                last_error = f"{type(exc).__name__}: {exc}"[:500]
                logger.exception("LLM call failed (attempt %d/%d)", attempt, self._max_attempts)
            else:
                return self._verify(output, change, context, prompt_version, extra_corpus)
            logger.warning("%s attempt %d failed: %s", purpose, attempt, last_error)
        return self._error(last_error, prompt_version)

    def _verify(
        self,
        output: LLMClassification,
        change: ChangeInput,
        context: RegulatoryContext,
        prompt_version: str,
        extra_corpus: list[str],
    ) -> ClassificationResult:
        problems = []
        corpus = _normalize(
            " ".join(
                [change.summary or "", change.diff or "", *extra_corpus]
                + [i.content for i in context.items]
            )
        )
        if output.status != "AMBIGUOUS" and not output.evidence:
            problems.append("no evidence for a definitive status")
        unverified_quotes = [e.quote for e in output.evidence if _normalize(e.quote) not in corpus]
        if unverified_quotes:
            problems.append(f"evidence not found in input: {unverified_quotes[:3]}")
        knowledge = _normalize(" ".join(f"{i.reference} {i.content}" for i in context.items))
        unknown = [
            name
            for name in output.related_technologies + output.related_parameters
            if _normalize(name) not in knowledge
        ]
        if unknown:
            problems.append(f"technologies/parameters not in knowledge: {unknown[:5]}")

        base = {
            "explanation": output.explanation,
            "evidence": output.evidence,
            "related_technologies": output.related_technologies,
            "related_parameters": output.related_parameters,
            "confidence": output.confidence,
            "classifier": self._model_id,
            "prompt_version": prompt_version,
        }
        if problems:
            return ClassificationResult(
                **base
                | {
                    "status": ClassificationStatus.PENDING_REVIEW,
                    "explanation": f"{output.explanation} [Unverified: {'; '.join(problems)}. "
                    f"Model proposed {output.status}.]",
                    "recommended_next_action": NextAction.HUMAN_REVIEW,
                }
            )
        return ClassificationResult(
            **base
            | {
                "status": ClassificationStatus(output.status),
                "recommended_next_action": NextAction(output.recommended_next_action),
            }
        )

    def _error(self, error: str, prompt_version: str) -> ClassificationResult:
        return ClassificationResult(
            status=ClassificationStatus.ERROR,
            explanation="Classification failed for technical reasons; the change was not assessed.",
            confidence=Confidence.LOW,
            recommended_next_action=NextAction.RETRY,
            classifier=self._model_id,
            prompt_version=prompt_version,
            error=error,
        )


def _normalize(text: str) -> str:
    return normalize_for_match(text)
