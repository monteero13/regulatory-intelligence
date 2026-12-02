import asyncio
import json

import httpx
import pytest

from contracts.investigation import InvestigationRequest, InvestigationStatus
from orchestrator.browser_client import HttpInvestigator, InvestigationRejected
from orchestrator.ports import DependencyUnavailable

REQUEST = InvestigationRequest(
    execution_id="e1",
    correlation_id="corr-1",
    change_id="chg-1",
    account_id="ana",
    source_url="https://www.example.gov/x",
    hints=["View amendment details"],
)


def _client(handler: httpx.MockTransport) -> HttpInvestigator:
    return HttpInvestigator(httpx.AsyncClient(base_url="http://browser", transport=handler))


def test_posts_request_with_correlation_and_parses_response() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"execution_id": "e1", "status": "COMPLETED"})

    result = asyncio.run(_client(httpx.MockTransport(handle)).investigate(REQUEST))
    assert result.status is InvestigationStatus.COMPLETED
    assert seen[0].url.path == "/v1/investigations"
    assert seen[0].headers["X-Correlation-ID"] == "corr-1"
    assert json.loads(seen[0].content)["hints"] == ["View amendment details"]


@pytest.mark.parametrize("status", [503, 504, 500])
def test_server_errors_mean_unavailable(status: int) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(status))
    with pytest.raises(DependencyUnavailable):
        asyncio.run(_client(transport).investigate(REQUEST))


def test_network_error_means_unavailable() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(DependencyUnavailable):
        asyncio.run(_client(httpx.MockTransport(handle)).investigate(REQUEST))


def test_client_errors_are_rejected_not_unavailable() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(422, json={"detail": "bad"}))
    with pytest.raises(InvestigationRejected):
        asyncio.run(_client(transport).investigate(REQUEST))
