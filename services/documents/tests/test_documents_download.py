import asyncio
from collections.abc import Callable

import httpx
import pytest

from documents.download import DocumentFetcher, DocumentRejected, DownloadFailed

PDF = b"%PDF-1.7\n" + b"x" * 100

Handler = Callable[[httpx.Request], httpx.Response]


def _fetcher(
    handler: Handler, ips: dict[str, str] | None = None, **kwargs: object
) -> DocumentFetcher:
    addresses = {"docs.example.gov": "93.184.216.34", **(ips or {})}

    async def resolver(host: str) -> list[str]:
        if host not in addresses:
            raise OSError("unknown host")
        return [addresses[host]]

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    options: dict[str, object] = {"max_bytes": 1_000, "resolver": resolver} | kwargs
    return DocumentFetcher(http, **options)  # type: ignore[arg-type]


def _fetch(fetcher: DocumentFetcher, url: str = "https://docs.example.gov/a.pdf") -> bytes:
    return asyncio.run(fetcher.fetch(url))


def test_downloads_pdf() -> None:
    assert _fetch(_fetcher(lambda _: httpx.Response(200, content=PDF))) == PDF


def test_follows_bounded_redirects_rechecking_each_hop() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/a.pdf":
            return httpx.Response(302, headers={"location": "/b.pdf"})
        return httpx.Response(200, content=PDF)

    assert _fetch(_fetcher(handle)) == PDF


def test_redirect_to_internal_host_is_blocked() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://mongodb:27017/"})

    with pytest.raises(DocumentRejected, match="non-public"):
        _fetch(_fetcher(handle, ips={"mongodb": "172.18.0.2"}))


def test_too_many_redirects() -> None:
    loop = _fetcher(lambda _: httpx.Response(302, headers={"location": "/again.pdf"}))
    with pytest.raises(DocumentRejected, match="redirects"):
        _fetch(loop)


@pytest.mark.parametrize(
    ("url", "ips"),
    [
        ("http://127.0.0.1/a.pdf", {"127.0.0.1": "127.0.0.1"}),
        ("http://internal/a.pdf", {"internal": "10.0.0.5"}),
        ("http://metadata/a.pdf", {"metadata": "169.254.169.254"}),
        ("file:///etc/passwd", {}),
    ],
)
def test_non_public_targets_rejected(url: str, ips: dict[str, str]) -> None:
    with pytest.raises(DocumentRejected):
        _fetch(_fetcher(lambda _: httpx.Response(200, content=PDF), ips=ips), url)


def test_allowlisted_private_host_is_allowed() -> None:
    fetcher = _fetcher(
        lambda _: httpx.Response(200, content=PDF),
        allowed_private_hosts=frozenset({"fixture-site"}),
    )
    assert _fetch(fetcher, "http://fixture-site/docs/a.pdf") == PDF


def test_declared_or_streamed_size_over_limit_rejected() -> None:
    big = PDF + b"y" * 2_000
    with pytest.raises(DocumentRejected, match="too large"):
        _fetch(_fetcher(lambda _: httpx.Response(200, content=big)))
    streamed = httpx.Response(200, stream=httpx.ByteStream(big))  # no content-length
    with pytest.raises(DocumentRejected, match="larger than"):
        _fetch(_fetcher(lambda _: streamed))


def test_non_pdf_rejected() -> None:
    with pytest.raises(DocumentRejected, match="not a PDF"):
        _fetch(_fetcher(lambda _: httpx.Response(200, content=b"<html>login</html>")))


@pytest.mark.parametrize("status", [404, 500])
def test_http_errors_fail(status: int) -> None:
    with pytest.raises(DownloadFailed, match=str(status)):
        _fetch(_fetcher(lambda _: httpx.Response(status)))


def test_network_and_dns_errors_fail() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(DownloadFailed):
        _fetch(_fetcher(handle))
    with pytest.raises(DownloadFailed, match="resolve"):
        _fetch(_fetcher(handle), "https://unknown.example/a.pdf")
