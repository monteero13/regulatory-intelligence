import json
import logging

import pytest

from common.log import JsonFormatter, current_trace, trace_context


def _record(message: str) -> logging.LogRecord:
    return logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)


def test_json_record_includes_service_and_trace() -> None:
    formatter = JsonFormatter("ingestion")
    with trace_context(correlation_id="corr-1", execution_id="exec-1"):
        entry = json.loads(formatter.format(_record("hello")))
    assert entry["service"] == "ingestion"
    assert entry["message"] == "hello"
    assert entry["correlation_id"] == "corr-1"
    assert entry["execution_id"] == "exec-1"
    assert "timestamp" in entry


def test_trace_context_is_restored_after_block() -> None:
    with trace_context(correlation_id="outer"):
        with trace_context(change_id="chg-1"):
            assert current_trace() == {"correlation_id": "outer", "change_id": "chg-1"}
        assert current_trace() == {"correlation_id": "outer"}
    assert current_trace() == {}


def test_unknown_trace_field_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown trace fields"):
        with trace_context(user="x"):
            pass


def test_uvicorn_loggers_are_routed_to_json_root() -> None:
    from common.log import configure_logging

    access = logging.getLogger("uvicorn.access")
    access.addHandler(logging.StreamHandler())
    access.propagate = False
    configure_logging("demo", "INFO")
    assert access.handlers == []
    assert access.propagate is True
    assert isinstance(logging.getLogger().handlers[0].formatter, JsonFormatter)
