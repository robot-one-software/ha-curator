"""SSRF-safe HTTP fetching for untrusted publisher URLs.

Home Assistant lives inside the user's private network, so every URL that
originates from an AI response or a web page is fetched through this client:
public hosts only, pinned DNS answers, bounded redirects/bytes, no cookies.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver

from .const import USER_AGENT

MAX_REDIRECTS = 5
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".arpa", ".intranet", ".corp")


class FetchError(Exception):
    """Raised when a URL is refused or cannot be fetched."""


@dataclass(slots=True)
class FetchResult:
    """A bounded HTTP response."""

    status: int
    final_url: str
    content_type: str
    body: bytes


def is_public_ip(value: str) -> bool:
    """Return True only for globally routable unicast addresses."""
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
    return ip.is_global and not ip.is_multicast


def validate_public_url(url: str, *, require_https: bool = False) -> str:
    """Validate that a URL is a plain public http(s) URL; return it normalised."""
    if not isinstance(url, str) or len(url) > 2048:
        raise FetchError("invalid url")
    url = url.strip()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as err:
        raise FetchError("malformed url") from err
    if parts.scheme not in ("http", "https"):
        raise FetchError(f"scheme not allowed: {parts.scheme or 'none'}")
    if require_https and parts.scheme != "https":
        raise FetchError("https required")
    if parts.username is not None or parts.password is not None:
        raise FetchError("credentials in url not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise FetchError("missing host")
    if port not in (None, 80, 443):
        raise FetchError("port not allowed")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        # A hostname: must look like a public DNS name.
        if "." not in host or host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
            raise FetchError("non-public hostname") from None
        # Reject numeric forms that some resolvers treat as IPs (e.g. 0x7f.1, 2130706433).
        if all(label.isdigit() or label.startswith("0x") for label in host.split(".")):
            raise FetchError("numeric hostname not allowed") from None
    else:
        if not is_public_ip(host):
            raise FetchError("non-public address")
    return url


class PublicOnlyResolver(AbstractResolver):
    """Resolver that refuses any answer containing a non-public address.

    The connection is made to the addresses returned here, so a hostname
    cannot be re-resolved to a private address after validation.
    """

    def __init__(self) -> None:
        """Initialise the resolver."""
        self._inner = ThreadedResolver()

    async def resolve(self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET):
        """Resolve and filter."""
        infos = await self._inner.resolve(host, port, family)
        if not infos:
            raise OSError(f"no addresses for {host}")
        for info in infos:
            if not is_public_ip(info["host"]):
                raise OSError(f"blocked non-public address for {host}")
        return infos

    async def close(self) -> None:
        """Close the resolver."""
        await self._inner.close()


class SafeFetcher:
    """Fetch untrusted public URLs with strict bounds."""

    def __init__(self, *, concurrency: int = 6) -> None:
        """Initialise the fetcher."""
        self._session: aiohttp.ClientSession | None = None
        self._sem = asyncio.Semaphore(concurrency)

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(resolver=PublicOnlyResolver(), limit=12, ttl_dns_cache=60)
            self._session = aiohttp.ClientSession(
                connector=connector,
                cookie_jar=aiohttp.DummyCookieJar(),
                headers={"User-Agent": USER_AGENT, "Accept-Language": "en;q=0.8,*;q=0.5"},
                timeout=aiohttp.ClientTimeout(total=20, connect=8),
                trust_env=False,
            )
        return self._session

    async def close(self) -> None:
        """Close the underlying session."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def fetch(
        self,
        url: str,
        *,
        max_bytes: int,
        accept: str = "*/*",
        require_https: bool = False,
        truncate: bool = False,
    ) -> FetchResult:
        """GET a public URL, following validated redirects manually.

        ``truncate`` keeps the first ``max_bytes`` (for HTML); otherwise an
        oversized body is an error (for images).
        """
        current = validate_public_url(url, require_https=require_https)
        session = self._get_session()
        async with self._sem:
            for _ in range(MAX_REDIRECTS + 1):
                try:
                    async with session.get(
                        current, allow_redirects=False, headers={"Accept": accept}
                    ) as resp:
                        if resp.status in (301, 302, 303, 307, 308):
                            location = resp.headers.get("Location")
                            if not location:
                                raise FetchError("redirect without location")
                            current = validate_public_url(
                                urljoin(current, location), require_https=require_https
                            )
                            continue
                        declared = resp.content_length
                        if declared is not None and declared > max_bytes and not truncate:
                            raise FetchError("response too large")
                        chunks: list[bytes] = []
                        size = 0
                        async for chunk in resp.content.iter_chunked(65536):
                            size += len(chunk)
                            if size > max_bytes:
                                if not truncate:
                                    raise FetchError("response too large")
                                chunks.append(chunk[: len(chunk) - (size - max_bytes)])
                                break
                            chunks.append(chunk)
                        return FetchResult(
                            status=resp.status,
                            final_url=current,
                            content_type=(resp.content_type or "").lower(),
                            body=b"".join(chunks),
                        )
                except FetchError:
                    raise
                except (aiohttp.ClientError, TimeoutError, OSError) as err:
                    raise FetchError(f"fetch failed: {type(err).__name__}") from err
        raise FetchError("too many redirects")
