from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from common.llm_audit import MAX_MESSAGE_CHARS, LLMAudit, llm_purpose
from common.log import trace_context


def _audit() -> tuple[LLMAudit, list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    return LLMAudit("orchestrator", "openai:qwen3", records.append), records


def test_records_prompt_response_purpose_and_trace() -> None:
    audit, records = _audit()
    run = uuid4()
    with (
        trace_context(execution_id="exec-1", change_id="chg-1"),
        llm_purpose("classify_relevance", "v1"),
    ):
        audit.on_chat_model_start({}, [[SystemMessage("rules"), HumanMessage("diff")]], run_id=run)
    reply = AIMessage(
        "",
        tool_calls=[{"name": "LLMClassification", "args": {"status": "RELEVANT"}, "id": "t1"}],
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    audit.on_llm_end(LLMResult(generations=[[ChatGeneration(message=reply)]]), run_id=run)

    [record] = records
    assert record["purpose"] == "classify_relevance" and record["prompt_version"] == "v1"
    assert record["execution_id"] == "exec-1" and record["change_id"] == "chg-1"
    assert [m["role"] for m in record["messages"]] == ["system", "human"]
    assert record["response"]["tool_calls"] == [
        {"name": "LLMClassification", "args": {"status": "RELEVANT"}}
    ]
    assert record["usage"]["input_tokens"] == 10 and record["outcome"] == "ok"
    assert record["service"] == "orchestrator" and record["model"] == "openai:qwen3"


def test_errors_are_recorded_and_long_messages_bounded() -> None:
    audit, records = _audit()
    run = uuid4()
    audit.on_chat_model_start({}, [[HumanMessage("x" * (MAX_MESSAGE_CHARS + 10))]], run_id=run)
    audit.on_llm_error(TimeoutError("slow"), run_id=run)
    [record] = records
    assert record["outcome"] == "error" and "TimeoutError" in record["error"]
    assert len(record["messages"][0]["content"]) == MAX_MESSAGE_CHARS
    assert record["messages"][0]["truncated_chars"] == MAX_MESSAGE_CHARS + 10


def test_recorder_failure_never_propagates() -> None:
    def broken(_: dict[str, Any]) -> None:
        raise ConnectionError("mongo down")

    audit = LLMAudit("svc", "m", broken)
    run = uuid4()
    audit.on_chat_model_start({}, [[HumanMessage("x")]], run_id=run)
    audit.on_llm_end(LLMResult(generations=[[ChatGeneration(message=AIMessage("ok"))]]), run_id=run)
