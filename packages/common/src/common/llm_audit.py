"""Audit of every LLM interaction: exact prompt, raw response, model, purpose (ADR 0015).

A LangChain callback records each chat-model call with the trace context (execution_id,
change_id, ...) and the purpose set by the caller. Records go to the append-only MongoDB
collection `llm_interactions`: a documented exception to single-writer ownership (ADR 0003),
safe because records are only inserted, never updated.
"""

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from common.log import current_trace

logger = logging.getLogger(__name__)

COLLECTION = "llm_interactions"
MAX_MESSAGE_CHARS = 20_000

_purpose: ContextVar[tuple[str, str | None]] = ContextVar(
    "llm_purpose", default=("unspecified", None)
)

Recorder = Callable[[dict[str, Any]], None]


@contextmanager
def llm_purpose(purpose: str, prompt_version: str | None = None) -> Iterator[None]:
    """Label the LLM calls made inside the block (e.g. "classify_relevance")."""
    token = _purpose.set((purpose, prompt_version))
    try:
        yield
    finally:
        _purpose.reset(token)


def _message(message: BaseMessage) -> dict[str, Any]:
    content = message.content if isinstance(message.content, str) else str(message.content)
    entry: dict[str, Any] = {"role": message.type, "content": content[:MAX_MESSAGE_CHARS]}
    if len(content) > MAX_MESSAGE_CHARS:
        entry["truncated_chars"] = len(content)
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        entry["tool_calls"] = [{"name": c["name"], "args": c["args"]} for c in tool_calls]
    return entry


class LLMAudit(BaseCallbackHandler):
    def __init__(self, service: str, model_id: str, recorder: Recorder) -> None:
        self._service = service
        self._model = model_id
        self._record = recorder
        self._pending: dict[UUID, dict[str, Any]] = {}

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        purpose, prompt_version = _purpose.get()
        self._pending[run_id] = {
            "started": time.monotonic(),
            "purpose": purpose,
            "prompt_version": prompt_version,
            "trace": current_trace(),
            "messages": [_message(m) for batch in messages for m in batch],
        }

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        generation = (
            response.generations[0][0] if response.generations and response.generations[0] else None
        )
        output: dict[str, Any] = {}
        usage: dict[str, Any] = {}
        if isinstance(generation, ChatGeneration):
            output = _message(generation.message)
            usage = dict(getattr(generation.message, "usage_metadata", None) or {})
        elif generation is not None:
            output = {"role": "ai", "content": generation.text[:MAX_MESSAGE_CHARS]}
        self._finish(run_id, {"response": output, "usage": usage, "outcome": "ok"})

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish(
            run_id, {"error": f"{type(error).__name__}: {error}"[:2_000], "outcome": "error"}
        )

    def _finish(self, run_id: UUID, result: dict[str, Any]) -> None:
        pending = self._pending.pop(run_id, None)
        if pending is None:
            return
        trace = pending.pop("trace")
        record = {
            "_id": uuid4().hex,
            "service": self._service,
            "model": self._model,
            "purpose": pending["purpose"],
            "prompt_version": pending["prompt_version"],
            "execution_id": trace.get("execution_id"),
            "change_id": trace.get("change_id"),
            "correlation_id": trace.get("correlation_id"),
            "account_id": trace.get("account_id"),
            "messages": pending["messages"],
            "duration_ms": round((time.monotonic() - pending["started"]) * 1000),
            "created_at": datetime.now(UTC),
            **result,
        }
        try:
            self._record(record)
        except Exception:
            # Audit must never break a decision; the gap is visible in logs.
            logger.exception("Could not record LLM interaction")


def mongo_recorder(uri: str, database: str) -> Recorder:
    """Synchronous insert (callbacks are sync); one small document per LLM call."""
    from pymongo import MongoClient

    client: MongoClient[dict[str, Any]] = MongoClient(uri, serverSelectionTimeoutMS=3_000)
    collection = client[database][COLLECTION]

    def record(document: dict[str, Any]) -> None:
        collection.insert_one(document)

    return record
