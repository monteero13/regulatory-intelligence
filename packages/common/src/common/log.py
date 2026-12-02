"""JSON logging with execution-scoped trace context (correlation_id, execution_id, ...)."""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

TRACE_FIELDS = ("correlation_id", "execution_id", "change_id", "account_id")

_trace_context: ContextVar[dict[str, str]] = ContextVar("trace_context", default={})  # noqa: B039


@contextmanager
def trace_context(**fields: str) -> Iterator[None]:
    """Bind trace fields for every log record emitted inside the block."""
    unknown = fields.keys() - set(TRACE_FIELDS)
    if unknown:
        raise ValueError(f"Unknown trace fields: {sorted(unknown)}")
    token = _trace_context.set(_trace_context.get() | fields)
    try:
        yield
    finally:
        _trace_context.reset(token)


def current_trace() -> dict[str, str]:
    return dict(_trace_context.get())


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self._service,
            "logger": record.name,
            "message": record.getMessage(),
            **_trace_context.get(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def configure_logging(service: str, level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # uvicorn installs its own plain-text handlers before the app factory runs: route its
    # records (including access logs) through the JSON root handler instead.
    for name in SERVER_LOGGERS:
        server_logger = logging.getLogger(name)
        server_logger.handlers.clear()
        server_logger.propagate = True
