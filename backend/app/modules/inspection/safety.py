"""Network, robots.txt, and per-domain request safety."""

import asyncio
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.limits import get_limit
from app.core.rate_limit import acquire_token


USER_AGENT = "CodeCelixLeadFinderInspector/1.0 (+https://codecelix.com)"
DOMAIN_REQUEST_INTERVAL_SECONDS = 2.0
DOMAIN_MAX_CONCURRENT = 2
ROBOTS_CACHE_SECONDS = 3600
MAX_ROBOTS_BYTES = 512_000
_domain_semaphores: dict[str, asyncio.Semaphore] = {}
_robots_cache: dict[str, tuple[float, RobotFileParser | bool | None]] = {}


class InspectionBlockedError(ValueError):
    """Raised when policy or safety checks prohibit fetching a page."""


def validate_url(url: str) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("website URL must use http or https")
    host = parsed.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("website resolves to a private or reserved address")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except socket.gaierror as exc:
        raise ValueError("website hostname could not be resolved") from exc
    if not addresses:
        raise ValueError("website hostname did not resolve to an address")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise ValueError("website resolves to a private or reserved address")


async def acquire_domain_slot(url: str) -> asyncio.Semaphore:
    """Acquire a per-host concurrency slot and distributed rate-limit token."""
    host = urlsplit(url).hostname
    if not host:
        raise ValueError("website URL must include a hostname")
    host = host.lower()
    max_concurrent = int(
        await get_limit("per_domain_max_concurrent", DOMAIN_MAX_CONCURRENT)
    )
    interval = float(
        await get_limit(
            "per_domain_request_interval_seconds",
            DOMAIN_REQUEST_INTERVAL_SECONDS,
        )
    )
    if max_concurrent < 1 or interval <= 0:
        raise ValueError("inspection domain rate limits must be positive")
    semaphore = _domain_semaphores.setdefault(
        host, asyncio.Semaphore(max_concurrent)
    )
    await semaphore.acquire()
    try:
        while not await acquire_token(
            f"inspection:{host}",
            rate_per_sec=1 / interval,
            burst_capacity=1,
        ):
            await asyncio.sleep(interval)
        return semaphore
    except BaseException:
        semaphore.release()
        raise


async def robots_allowed(url: str) -> bool:
    """Return whether the configured inspector user agent may fetch the URL."""
    validate_url(url)
    parsed = urlsplit(url)
    host_key = f"{parsed.scheme}://{parsed.netloc}"
    now = time.monotonic()
    cached = _robots_cache.get(host_key)
    if cached and now - cached[0] < ROBOTS_CACHE_SECONDS:
        parser = cached[1]
        if parser is False:
            return False
        return parser is None or parser.can_fetch(USER_AGENT, url)

    robots_url = urlunsplit((parsed.scheme, parsed.netloc, "/robots.txt", "", ""))
    current_url = robots_url
    try:
        async with httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(5.0),
            headers={"User-Agent": USER_AGENT},
        ) as client:
            for redirect_number in range(6):
                validate_url(current_url)
                semaphore = await acquire_domain_slot(current_url)
                try:
                    async with client.stream("GET", current_url) as response:
                        if response.is_redirect:
                            location = response.headers.get("location")
                            if redirect_number == 5 or not location:
                                _robots_cache[host_key] = (now, False)
                                return False
                            current_url = urljoin(current_url, location)
                            continue
                        if 400 <= response.status_code < 500:
                            _robots_cache[host_key] = (now, None)
                            return True
                        if response.status_code != 200:
                            _robots_cache[host_key] = (now, False)
                            return False
                        chunks = bytearray()
                        async for chunk in response.aiter_bytes():
                            remaining = MAX_ROBOTS_BYTES - len(chunks)
                            if remaining <= 0:
                                break
                            chunks.extend(chunk[:remaining])
                            if len(chunk) > remaining:
                                break
                        body = bytes(chunks)
                        break
                finally:
                    semaphore.release()
            else:
                _robots_cache[host_key] = (now, False)
                return False
    except (httpx.HTTPError, OSError, ValueError):
        _robots_cache[host_key] = (now, False)
        return False

    parser = RobotFileParser()
    parser.set_url(current_url)
    parser.parse(body[:MAX_ROBOTS_BYTES].decode("utf-8", errors="replace").splitlines())
    _robots_cache[host_key] = (now, parser)
    return parser.can_fetch(USER_AGENT, url)
