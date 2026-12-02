"""HTTP clients for the browser and documents services (ADR 0002, 0009, 0010).

Network errors, timeouts and 5xx -> DependencyUnavailable (recoverable -> PENDING_REVIEW).
Other non-200 -> ServiceRejected: a contract bug, not retried.
"""

import httpx
from pydantic import BaseModel

from common.app import CORRELATION_HEADER
from contracts.investigation import InvestigationRequest, InvestigationResponse
from contracts.screening import ScreeningRequest, ScreeningResponse
from orchestrator.ports import DependencyUnavailable


class ServiceRejected(ValueError):
    """4xx from a service: non-transient (ValueError is excluded from graph retries)."""


# Backwards-compatible name used by the investigation client tests.
InvestigationRejected = ServiceRejected


async def _post[T: BaseModel](
    http: httpx.AsyncClient,
    path: str,
    body: BaseModel,
    correlation_id: str,
    response_model: type[T],
) -> T:
    service = str(http.base_url)
    try:
        response = await http.post(
            path, json=body.model_dump(mode="json"), headers={CORRELATION_HEADER: correlation_id}
        )
    except httpx.TransportError as exc:  # includes timeouts
        raise DependencyUnavailable(f"{service} unreachable: {exc!r}") from exc
    if response.status_code >= 500:
        raise DependencyUnavailable(f"{service} HTTP {response.status_code}")
    if response.status_code != 200:
        raise ServiceRejected(f"{service} HTTP {response.status_code}: {response.text[:300]}")
    return response_model.model_validate_json(response.content)


class HttpInvestigator:
    def __init__(self, http: httpx.AsyncClient) -> None:
        """`http` carries the browser base URL and a timeout above the browser's own budget."""
        self._http = http

    async def investigate(self, request: InvestigationRequest) -> InvestigationResponse:
        return await _post(
            self._http,
            "/v1/investigations",
            request,
            request.correlation_id,
            InvestigationResponse,
        )


class HttpScreener:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def screen(self, request: ScreeningRequest) -> ScreeningResponse:
        return await _post(
            self._http, "/v1/screenings", request, request.correlation_id, ScreeningResponse
        )
