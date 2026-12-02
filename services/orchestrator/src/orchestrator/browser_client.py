"""HTTP client for the browser service (contract: contracts.investigation, ADR 0002/0009)."""

import httpx

from common.app import CORRELATION_HEADER
from contracts.investigation import InvestigationRequest, InvestigationResponse
from orchestrator.ports import DependencyUnavailable


class InvestigationRejected(ValueError):
    """4xx from the browser service: a contract bug, not retried (non-transient)."""


class HttpInvestigator:
    def __init__(self, http: httpx.AsyncClient) -> None:
        """`http` carries the browser base URL and a timeout above the browser's own budget."""
        self._http = http

    async def investigate(self, request: InvestigationRequest) -> InvestigationResponse:
        try:
            response = await self._http.post(
                "/v1/investigations",
                json=request.model_dump(mode="json"),
                headers={CORRELATION_HEADER: request.correlation_id},
            )
        except httpx.TransportError as exc:  # includes timeouts
            raise DependencyUnavailable(f"browser service unreachable: {exc!r}") from exc
        if response.status_code >= 500:
            raise DependencyUnavailable(f"browser service HTTP {response.status_code}")
        if response.status_code != 200:
            raise InvestigationRejected(
                f"browser service HTTP {response.status_code}: {response.text[:300]}"
            )
        return InvestigationResponse.model_validate_json(response.content)
