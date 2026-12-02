"""Consumer bookkeeping with fakes (broker behavior is covered by integration tests)."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from contracts import ChangeNormalizedV1, EventEnvelope
from orchestrator.consumer import RETRY_HEADER, ChangeConsumer
from orchestrator.runner import RunOutcome


class FakeMessage:
    def __init__(self, body: bytes, headers: dict[str, Any] | None = None) -> None:
        self.body = body
        self.headers = headers or {}
        self.message_id = "m1"
        self.content_type = "application/json"
        self.correlation_id = "c"
        self.acked = False
        self.rejected = False

    async def ack(self) -> None:
        self.acked = True

    async def reject(self, requeue: bool = False) -> None:
        self.rejected = True


class FakeRunner:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def run(self, change_id: str, account_id: str, correlation_id: str) -> RunOutcome:
        if self.error:
            raise self.error
        return RunOutcome.COMPLETED


class FakeHistory:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.attempts: list[dict[str, Any]] = []

    async def record_attempt(self, attempt: dict[str, Any]) -> None:
        if self.fail:
            raise ConnectionError("mongo down")
        self.attempts.append(attempt)


def _body() -> bytes:
    event = EventEnvelope[ChangeNormalizedV1].model_validate(
        {
            "event_type": "change.normalized",
            "event_version": 1,
            "execution_id": "x",
            "correlation_id": "chg-corr",
            "account_id": "ana",
            "payload": {
                "change_id": "9d2e1f0a-8b7c-5d6e-9f0a-1b2c3d4e5f60",
                "source_url": "https://www.example.gov/x",
                "detected_at": datetime.now(UTC).isoformat(),
                "pagecrawl_page_id": 1,
                "pagecrawl_check_id": 2,
                "pagecrawl_status": "notified",
            },
        }
    )
    return event.model_dump_json().encode()


def _consumer(runner: FakeRunner, history: FakeHistory, max_attempts: int = 1) -> ChangeConsumer:
    return ChangeConsumer(
        runner,  # type: ignore[arg-type]
        channel=None,  # type: ignore[arg-type]  # not used: max_attempts=1 never republishes
        max_attempts=max_attempts,
        retry_delay_seconds=0,
        history=history,
    )


def test_successful_attempt_is_recorded() -> None:
    history, message = FakeHistory(), FakeMessage(_body(), {RETRY_HEADER: 2})
    asyncio.run(_consumer(FakeRunner(), history).handle(message))  # type: ignore[arg-type]
    [attempt] = history.attempts
    assert attempt["outcome"] == "COMPLETED" and attempt["retry_count"] == 2
    assert attempt["correlation_id"] == "chg-corr"
    assert attempt["duration_ms"] >= 0
    assert message.acked


def test_failed_attempt_is_recorded_before_dead_lettering() -> None:
    history, message = FakeHistory(), FakeMessage(_body())
    asyncio.run(_consumer(FakeRunner(RuntimeError("boom")), history).handle(message))  # type: ignore[arg-type]
    [attempt] = history.attempts
    assert attempt["outcome"] == "FAILED" and "RuntimeError: boom" in attempt["error"]
    assert message.rejected


def test_history_failure_never_changes_message_handling() -> None:
    message = FakeMessage(_body())
    asyncio.run(_consumer(FakeRunner(), FakeHistory(fail=True)).handle(message))  # type: ignore[arg-type]
    assert message.acked


def _handle(consumer: ChangeConsumer, message: FakeMessage) -> None:
    asyncio.run(consumer.handle(message))  # type: ignore[arg-type]


def test_runs_are_counted_by_outcome() -> None:
    from prometheus_client import REGISTRY

    def count(outcome: str) -> float:
        labels = {"outcome": outcome}
        return REGISTRY.get_sample_value("ri_orchestrator_workflow_runs_total", labels) or 0

    before_ok, before_failed, before_bad = count("COMPLETED"), count("FAILED"), count("UNREADABLE")
    _handle(_consumer(FakeRunner(), FakeHistory()), FakeMessage(_body()))
    _handle(_consumer(FakeRunner(RuntimeError("x")), FakeHistory()), FakeMessage(_body()))
    _handle(_consumer(FakeRunner(), FakeHistory()), FakeMessage(b"not json"))
    assert count("COMPLETED") == before_ok + 1
    assert count("FAILED") == before_failed + 1
    assert count("UNREADABLE") == before_bad + 1
