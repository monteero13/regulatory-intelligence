"""FastAPI application factory with liveness, readiness and correlation-ID propagation."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from common.log import configure_logging, trace_context
from common.settings import BaseServiceSettings

CORRELATION_HEADER = "X-Correlation-ID"

ReadinessCheck = Callable[[], Coroutine[Any, Any, None]]
"""Raises on failure; returning normally means the dependency is ready."""

logger = logging.getLogger(__name__)


def create_app(
    settings: BaseServiceSettings,
    readiness_checks: Mapping[str, ReadinessCheck] | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    """`lifespan` owns long-lived resources and background workers (start/stop with the app)."""
    configure_logging(settings.service_name, settings.log_level)
    checks = dict(readiness_checks or {})
    app = FastAPI(title=settings.service_name, lifespan=lifespan)

    @app.middleware("http")
    async def correlation(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        correlation_id = request.headers.get(CORRELATION_HEADER) or str(uuid4())
        with trace_context(correlation_id=correlation_id):
            response = await call_next(request)
        response.headers[CORRELATION_HEADER] = correlation_id
        return response

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": settings.service_name}

    @app.get("/ready")
    async def ready() -> JSONResponse:
        results = {
            name: await _run_check(name, check, settings.readiness_timeout_seconds)
            for name, check in checks.items()
        }
        ok = all(r == "ok" for r in results.values())
        return JSONResponse(
            status_code=200 if ok else 503,
            content={"status": "ready" if ok else "unavailable", "checks": results},
        )

    return app


async def _run_check(name: str, check: ReadinessCheck, limit_seconds: float) -> str:
    try:
        async with asyncio.timeout(limit_seconds):
            await check()
    except Exception:
        # Details go to the log only; the response must not leak internals.
        logger.exception("Readiness check failed: %s", name)
        return "fail"
    return "ok"
