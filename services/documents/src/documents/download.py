"""Safe document download (trust boundary: URLs come from scraped web pages).

- Only http(s); hosts resolving to non-public IPs are blocked unless explicitly allowed (SSRF).
- Redirects followed manually (each hop re-checked), bounded.
- Streamed with a hard size limit; content must carry the PDF signature.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urljoin, urlsplit

import httpx

PDF_SIGNATURE = b"%PDF-"
SIGNATURE_WINDOW = 1024  # the PDF header may be preceded by a few bytes

Resolver = Callable[[str], Awaitable[list[str]]]


class DocumentRejected(Exception):
    """Policy rejection: not a PDF, too large, blocked host. Not retried."""


class DownloadFailed(Exception):
    """Network or HTTP error while downloading. May succeed later."""


async def resolve_host(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list({str(info[4][0]) for info in infos})


class DocumentFetcher:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        max_bytes: int,
        allowed_private_hosts: frozenset[str] = frozenset(),
        max_redirects: int = 3,
        resolver: Resolver = resolve_host,
        user_agent: str | None = None,
    ) -> None:
        self._http = http
        self._headers = (
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/pdf,*/*;q=0.8",
                "Accept-Language": "en,es;q=0.8",
            }
            if user_agent
            else {}
        )
        self._max_bytes = max_bytes
        self._allowed = allowed_private_hosts
        self._max_redirects = max_redirects
        self._resolve = resolver

    async def fetch(self, url: str) -> bytes:
        current = url
        for _ in range(self._max_redirects + 1):
            await self._check_target(current)
            try:
                async with self._http.stream(
                    "GET", current, headers=self._headers, follow_redirects=False
                ) as response:
                    if response.is_redirect:
                        current = urljoin(current, response.headers.get("location", ""))
                        continue
                    if response.status_code != 200:
                        raise DownloadFailed(f"HTTP {response.status_code}")
                    return await self._read_pdf(response)
            except httpx.TransportError as exc:
                raise DownloadFailed(f"download failed: {exc!r}") from exc
        raise DocumentRejected(f"more than {self._max_redirects} redirects")

    async def _check_target(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise DocumentRejected(f"unsupported URL: {url[:200]}")
        host = parts.hostname
        if host in self._allowed:
            return
        try:
            addresses = await self._resolve(host)
        except OSError as exc:
            raise DownloadFailed(f"cannot resolve {host}: {exc}") from exc
        # ponytail: checked before the request; DNS rebinding between check and connect is not
        # covered. Pin resolved IPs in the transport if documents come from hostile sources.
        for address in addresses:
            if not ipaddress.ip_address(address).is_global:
                raise DocumentRejected(f"blocked non-public host {host} ({address})")

    async def _read_pdf(self, response: httpx.Response) -> bytes:
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self._max_bytes:
            raise DocumentRejected(f"document too large: {declared} bytes")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data += chunk
            if len(data) > self._max_bytes:
                raise DocumentRejected(f"document larger than {self._max_bytes} bytes")
        if PDF_SIGNATURE not in data[:SIGNATURE_WINDOW]:
            raise DocumentRejected("not a PDF (missing %PDF- signature)")
        return bytes(data)
